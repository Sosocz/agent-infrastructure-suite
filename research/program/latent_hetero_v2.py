"""Heterogeneous latent interoperability, v2: three architectures, review fixes, bootstrap by file.

Run from the repository root with the local model environment:
    E:/AI/Qwen3-Base/.venv/Scripts/python -m research.program.latent_hetero_v2 --output PATH
        [--gemma http://127.0.0.1:8092]
The protocol (latent-hetero-v2-protocol.json) is hashed and loaded before any inference. The
corpus is frozen in research/program/data/latent-corpus-v2.jsonl: written once, verified after.
Nothing is downloaded. The optional Gemma encoder is a local llama.cpp server started with
--embeddings --pooling mean; the report says whether it was used.
"""

import argparse
import ast
import json
import re
import time
import urllib.request
from pathlib import Path

import torch

from research.program.latent_hetero import (
    MINILM,
    QWEN,
    ROOT,
    embed,
    relative,
    ridge,
    sha,
    sha_file,
)

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE / "data" / "latent-corpus-v2.jsonl"
CACHE = HERE.parents[1] / ".local" / "t79" / "latent"
GRID = (1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0)


def _excluded(path):
    return any(
        p.startswith(".") or p in ("node_modules", "graphify-out", "__pycache__", "site-packages")
        or "venv" in p
        for p in path.relative_to(ROOT).parts
    )


def _sentences(text):
    for raw in re.split(r"(?<=[.!?])\s+|\n+", text):
        s = re.sub(r"\s+", " ", raw.strip().lstrip("#>*- |")).strip()
        if 40 <= len(s) <= 300 and not s.startswith("```"):
            yield s


def corpus(spec):
    """Sentences of our own texts: Markdown for three folders, docstrings for backend/."""
    seen, rows = set(), []
    for folder in spec["folders"]:
        pattern = "*.py" if folder == "backend" else "*.md"
        for path in sorted((ROOT / folder).rglob(pattern)):
            if _excluded(path):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if folder == "backend":
                try:
                    tree = ast.parse(text)
                except SyntaxError:
                    continue
                docs = [
                    ast.get_docstring(n)
                    for n in ast.walk(tree)
                    if isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef)
                ]
                text = "\n".join(d for d in docs if d)
            rel = path.relative_to(ROOT).as_posix()
            for s in _sentences(text):
                if s not in seen:
                    seen.add(s)
                    rows.append({"text": s, "label": folder, "file": rel})
    kept = []
    for folder in spec["folders"]:
        mine = sorted((r for r in rows if r["label"] == folder), key=lambda r: sha(r["text"]))
        kept += mine[: spec["per_class_cap"]]
    kept.sort(key=lambda r: sha(r["text"]))
    return kept


def frozen_corpus(protocol):
    """The corpus snapshot, with a split by file stratified per class."""
    if SNAPSHOT.exists():
        rows = [json.loads(line) for line in SNAPSHOT.read_text(encoding="utf-8").splitlines()]
        return rows, sha(SNAPSHOT.read_bytes())
    spec = protocol["corpus"]
    rows = corpus(spec)
    for label in spec["folders"]:
        mine = [r for r in rows if r["label"] == label]
        counts = {}
        for r in mine:
            counts[r["file"]] = counts.get(r["file"], 0) + 1
        test, taken = set(), 0
        for f in sorted(counts, key=sha):
            if taken >= spec["test_fraction"] * len(mine):
                break
            test.add(f)
            taken += counts[f]
        if len(test) == len(counts):  # keep at least one training file per class
            test.discard(sorted(counts, key=sha)[-1])
        for r in mine:
            r["split"] = "test" if r["file"] in test else "train"
    SNAPSHOT.parent.mkdir(exist_ok=True)
    SNAPSHOT.write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
        encoding="utf-8",
    )
    return rows, sha(SNAPSHOT.read_bytes())


def gemma_embed(url, texts, batch=16):
    out = []
    for i in range(0, len(texts), batch):
        body = json.dumps({"input": texts[i : i + batch]}).encode()
        req = urllib.request.Request(
            url + "/v1/embeddings", data=body, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=600) as r:
            data = json.loads(r.read())["data"]
        out += [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]
    return torch.tensor(out, dtype=torch.float64)


def cached(name, corpus_sha, make):
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{name}-{corpus_sha[:16]}.pt"
    if path.exists():
        return torch.load(path)
    value = make()
    torch.save(value, path)
    return value


def folds_of(files, k=5):
    """Fold of each sentence: its file's hash, so a file never sits on both sides."""
    return torch.tensor([int(sha(f), 16) % k for f in files])


def grouped_cv(fit, score, fold):
    best = None
    for lam in GRID:
        total = sum(score(fit(fold != f, lam), fold == f) for f in fold.unique().tolist())
        if best is None or total < best[0]:
            best = (total, lam)
    return best[1]


def fit_map(x, y, fold):
    lam = grouped_cv(
        lambda tr, lam: ridge(x[tr], y[tr], lam),
        lambda m, te: float(((m(x[te]) - y[te]) ** 2).sum()),
        fold,
    )
    return ridge(x, y, lam), lam


def probe(x, labels, k, fold):
    onehot = torch.nn.functional.one_hot(labels, k).double()
    lam = grouped_cv(
        lambda tr, lam: ridge(x[tr], onehot[tr], lam),
        lambda m, te: -float((m(x[te]).argmax(1) == labels[te]).double().sum()),
        fold,
    )
    m = ridge(x, onehot, lam)
    return lambda z: m(z).argmax(1)


def standard_procrustes(x, y):
    """Center, scale to unit Frobenius norm, project both on d principal axes, rotate."""
    mx, my = x.mean(0), y.mean(0)
    sx, sy = (x - mx).norm(), (y - my).norm()
    d = min(x.shape[1], y.shape[1], len(x) - 1)
    vx = torch.linalg.svd((x - mx) / sx, full_matrices=False)[2][:d].T
    vy = torch.linalg.svd((y - my) / sy, full_matrices=False)[2][:d].T
    u, _, wt = torch.linalg.svd((((x - mx) / sx) @ vx).T @ (((y - my) / sy) @ vy))
    r = u @ wt
    return lambda z: ((((z - mx) / sx) @ vx @ r) @ vy.T) * sy + my


def mutual_knn(x, y, k=10):
    """Huh et al. 2024: mean overlap of the k nearest neighbours (cosine) in the two spaces."""

    def knn(z):
        z = torch.nn.functional.normalize(z - z.mean(0), dim=1)
        s = z @ z.T
        s.fill_diagonal_(-2)
        return s.topk(k, dim=1).indices

    a, b = knn(x), knn(y)
    return float(
        sum(len(set(a[i].tolist()) & set(b[i].tolist())) for i in range(len(x))) / (k * len(x))
    )


def bootstrap(correct, files, resamples=2000, seed=79):
    """Rate and 95 percent percentile interval, resampling whole files (cluster bootstrap)."""
    gen = torch.Generator().manual_seed(seed)
    ids = sorted(set(files))
    index = {f: i for i, f in enumerate(ids)}
    g = torch.tensor([index[f] for f in files])
    hits = torch.zeros(len(ids), dtype=torch.float64).index_add_(0, g, correct.double())
    count = torch.zeros(len(ids), dtype=torch.float64).index_add_(0, g, torch.ones(len(g)).double())
    draw = torch.randint(len(ids), (resamples, len(ids)), generator=gen)
    rates = hits[draw].sum(1) / count[draw].sum(1)
    lo, hi = torch.quantile(rates, torch.tensor([0.025, 0.975], dtype=torch.float64)).tolist()
    return {
        "rate": float(correct.double().mean()),
        "n": len(correct),
        "files": len(ids),
        "ci95_cluster_bootstrap": [lo, hi],
    }


def top1_hits(query, keys):
    q = torch.nn.functional.normalize(query, dim=1)
    k = torch.nn.functional.normalize(keys, dim=1)
    return (q @ k.T).argmax(1) == torch.arange(len(q))


def direction(src, dst, labels, files, tr, te, ladder, k, pool):
    """Map src -> dst, probe trained in dst, evaluated on mapped test sentences."""
    tr_files = [f for f, t in zip(files, tr.tolist(), strict=True) if t]
    te_files = [f for f, t in zip(files, te.tolist(), strict=True) if t]
    fold = folds_of(tr_files)
    xs_tr, xs_te, yd_tr, yd_te = src[tr], src[te], dst[tr], dst[te]
    lab_tr, lab_te = labels[tr], labels[te]
    native = probe(yd_tr, lab_tr, k, fold)
    out = {
        "native_probe": bootstrap(native(yd_te) == lab_te, te_files),
        "mutual_knn_256_train_anchors": mutual_knn(xs_tr[:256], yd_tr[:256]),
        "methods": {},
    }
    # Anchors: a prefix of the training sentences in hash order (spread over files).
    for n in ladder:
        size = len(xs_tr) if n == "all_train" else min(n, len(xs_tr))
        xa, ya, fa = xs_tr[:size], yd_tr[:size], fold[:size]
        row = {"anchors": size}
        if len(fa.unique()) >= 2:
            m, lam = fit_map(xa, ya, fa)
        else:
            m, lam = ridge(xa, ya, 1.0), 1.0
        t = m(xs_te)
        row["ridge"] = {
            "lambda": lam,
            "retrieval_top1": bootstrap(top1_hits(t[:pool], yd_te[:pool]), te_files[:pool]),
            "probe_transfer": bootstrap(native(t) == lab_te, te_files),
        }
        if size >= 8:
            p = standard_procrustes(xa, ya)(xs_te)
            row["procrustes_standardized"] = {
                "retrieval_top1": bootstrap(top1_hits(p[:pool], yd_te[:pool]), te_files[:pool]),
                "probe_transfer": bootstrap(native(p) == lab_te, te_files),
            }
        rx, ry = relative(xa), relative(ya)
        rel_probe = probe(ry(yd_tr), lab_tr, k, fold)
        row["relative"] = {
            "retrieval_top1": bootstrap(
                top1_hits(rx(xs_te)[:pool], ry(yd_te)[:pool]), te_files[:pool]
            ),
            "probe_transfer": bootstrap(rel_probe(rx(xs_te)) == lab_te, te_files),
        }
        out["methods"][str(n)] = row
    return out


def spearman(a, b):
    ra = torch.tensor(a).argsort().argsort().double()
    rb = torch.tensor(b).argsort().argsort().double()
    ra, rb = ra - ra.mean(), rb - rb.mean()
    return float((ra * rb).sum() / (ra.norm() * rb.norm()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--gemma", default=None, help="local llama.cpp server URL")
    args = parser.parse_args()
    protocol_bytes = (HERE / "latent-hetero-v2-protocol.json").read_bytes()
    protocol = json.loads(protocol_bytes)
    torch.manual_seed(protocol["seed"])
    started = time.perf_counter()
    rows, corpus_sha = frozen_corpus(protocol)
    folders = protocol["corpus"]["folders"]
    texts = [r["text"] for r in rows]
    files = [r["file"] for r in rows]
    labels = torch.tensor([folders.index(r["label"]) for r in rows])
    tr = torch.tensor([r["split"] == "train" for r in rows])
    te = torch.tensor([r["split"] == "test" for r in rows])

    seconds = {}
    t0 = time.perf_counter()
    spaces = {
        "minilm": cached(
            "minilm",
            corpus_sha,
            lambda: torch.nn.functional.normalize(
                embed(MINILM, texts, [-1], torch.float32)[-1], dim=1
            ),
        )
    }
    seconds["minilm"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    spaces["qwen14"] = cached(
        "qwen14", corpus_sha, lambda: embed(QWEN, texts, [14], torch.bfloat16)[14]
    )
    seconds["qwen14"] = time.perf_counter() - t0
    gemma_used = False
    if args.gemma:
        t0 = time.perf_counter()
        spaces["gemma"] = cached("gemma", corpus_sha, lambda: gemma_embed(args.gemma, texts))
        seconds["gemma"] = time.perf_counter() - t0
        gemma_used = True

    k, pool = len(folders), min(protocol["retrieval_pool"], int(te.sum()))
    results = {}
    names = list(spaces)
    for a in names:
        for b in names:
            if a == b:
                continue
            primary = (a, b) == ("minilm", "qwen14")
            ladder = protocol["anchors"] if primary else [256, "all_train"]
            results[f"{a}->{b}"] = direction(
                spaces[a], spaces[b], labels, files, tr, te, ladder, k, pool
            )

    main_dir = results["minilm->qwen14"]
    best = main_dir["methods"]["all_train"]["ridge"]
    chance = 1 / pool
    test_labels = labels[te]
    majority = max(int((test_labels == c).sum()) for c in range(k)) / len(test_labels)
    h1 = (
        best["retrieval_top1"]["rate"] >= 0.5
        and best["retrieval_top1"]["ci95_cluster_bootstrap"][0] > 10 * chance
    )

    def h2(row):
        p = row["ridge"]["probe_transfer"]
        return (
            p["rate"] >= 0.8 * main_dir["native_probe"]["rate"]
            and p["ci95_cluster_bootstrap"][0] > majority
        )

    meeting = [
        main_dir["methods"][str(n)]["anchors"]
        for n in protocol["anchors"]
        if h2(main_dir["methods"][str(n)])
    ]
    pairs = sorted(results)
    ratio = [
        results[p]["methods"]["all_train"]["ridge"]["probe_transfer"]["rate"]
        / results[p]["native_probe"]["rate"]
        for p in pairs
    ]
    align = [results[p]["mutual_knn_256_train_anchors"] for p in pairs]
    report = {
        "protocol_sha256": sha(protocol_bytes),
        "corpus": {
            "snapshot_sha256": corpus_sha,
            "sentences": len(rows),
            "train": int(tr.sum()),
            "test": int(te.sum()),
            "per_label_test": {f: int(((labels == i) & te).sum()) for i, f in enumerate(folders)},
            "per_label_train": {f: int(((labels == i) & tr).sum()) for i, f in enumerate(folders)},
            "test_files": len({f for f, t in zip(files, te.tolist(), strict=True) if t}),
        },
        "models": {
            "minilm_sha256": sha_file(MINILM / "model.safetensors"),
            "qwen_sha256": sha_file(QWEN / "model.safetensors"),
            "gemma_used": gemma_used,
        },
        "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
        "chance_retrieval": chance,
        "majority_test_rate": majority,
        "results": results,
        "h4_exploratory": {
            "pairs": pairs,
            "transfer_ratio_all_anchors": ratio,
            "mutual_knn_256": align,
            "spearman": spearman(align, ratio) if len(pairs) > 2 else None,
        },
        "verdicts": {
            "H1_retrieval": h1,
            "H2_capability_transfer_4_classes": h2(main_dir["methods"]["all_train"]),
            "H3_smallest_tested_anchor_count_meeting_H2": min(meeting) if meeting else None,
        },
        "seconds": seconds | {"total": time.perf_counter() - started},
        "non_claims": protocol["non_claims"],
    }
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["verdicts"]), json.dumps(report["corpus"]["per_label_test"]))


if __name__ == "__main__":
    main()
