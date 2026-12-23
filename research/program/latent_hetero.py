"""Heterogeneous latent interoperability: MiniLM (encoder) <-> Qwen3-0.6B-Base (decoder).

Run from the repository root with the local model environment:
    E:/AI/Qwen3-Base/.venv/Scripts/python -m research.program.latent_hetero --output PATH
The protocol file is hashed and loaded before any inference; thresholds come only from it.
Nothing is downloaded: both models are read with local_files_only.
"""

import argparse
import hashlib
import json
import re
import time
from importlib.metadata import version
from pathlib import Path

import torch
from transformers import AutoModel, AutoTokenizer

from backend.engines.pulse_trial import clopper_pearson

ROOT = Path(__file__).resolve().parents[2]
MINILM = Path.home() / (
    ".cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots/"
    "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
)
QWEN = Path("E:/AI/Qwen3-Base/model")
FOLDERS = ("docs", "research", "coord", "integrations")
SKIP = ("node_modules", ".local", "graphify-out", "__pycache__")


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def corpus(cap):
    seen, rows = set(), []
    for folder in FOLDERS:
        for path in sorted((ROOT / folder).rglob("*.md")):
            rel = path.relative_to(ROOT).as_posix()
            if any(part in SKIP for part in path.parts):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for raw in re.split(r"(?<=[.!?])\s+|\n+", text):
                s = re.sub(r"\s+", " ", raw.strip().lstrip("#>*- |")).strip()
                if not 40 <= len(s) <= 300 or s.startswith("```") or s in seen:
                    continue
                seen.add(s)
                rows.append({"text": s, "label": folder, "file": rel})
    kept = []
    for folder in FOLDERS:
        mine = sorted((r for r in rows if r["label"] == folder), key=lambda r: sha(r["text"]))
        kept += mine[:cap]
    for r in kept:
        bucket = int(sha(r["file"]), 16) % 10
        r["split"] = "train" if bucket <= 5 else "test" if bucket >= 8 else "unused"
    kept.sort(key=lambda r: sha(r["text"]))
    return kept


@torch.no_grad()
def embed(path, texts, layers, dtype, batch=64):
    tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = AutoModel.from_pretrained(path, local_files_only=True, dtype=dtype).cuda().eval()
    out = {layer: [] for layer in layers}
    for i in range(0, len(texts), batch):
        enc = tok(
            texts[i : i + batch], padding=True, truncation=True, max_length=256, return_tensors="pt"
        ).to("cuda")
        hidden = model(**enc, output_hidden_states=True).hidden_states
        mask = enc["attention_mask"].unsqueeze(-1).float()
        for layer in layers:
            h = hidden[layer].float()
            out[layer].append(((h * mask).sum(1) / mask.sum(1)).cpu().double())
    del model
    torch.cuda.empty_cache()
    return {layer: torch.cat(v) for layer, v in out.items()}


def ridge(x, y, lam):
    mx, my = x.mean(0), y.mean(0)
    xc, yc = x - mx, y - my
    eye = torch.eye(x.shape[1], dtype=x.dtype)
    w = torch.linalg.solve(xc.T @ xc + lam * eye, xc.T @ yc)
    return lambda z: (z - mx) @ w + my


GRID = (1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0)


def cv(fit, score, n, folds=5):
    best = None
    for lam in GRID:
        total = 0.0
        for f in range(folds):
            test = torch.arange(n) % folds == f
            total += score(fit(~test, lam), test)
        if best is None or total < best[0]:
            best = (total, lam)
    return best[1]


def fit_map(x, y):
    lam = cv(
        lambda tr, lam: ridge(x[tr], y[tr], lam),
        lambda m, te: float(((m(x[te]) - y[te]) ** 2).mean()),
        len(x),
    )
    return ridge(x, y, lam), lam


def procrustes(x, y):
    """Orthogonal map between the top-d principal subspaces, d = the smaller dimension."""
    mx, my = x.mean(0), y.mean(0)
    d = min(x.shape[1], y.shape[1])
    vx = torch.linalg.svd(x - mx, full_matrices=False)[2][:d].T
    vy = torch.linalg.svd(y - my, full_matrices=False)[2][:d].T
    u, _, wt = torch.linalg.svd(((x - mx) @ vx).T @ ((y - my) @ vy))
    r = u @ wt
    return lambda z: ((z - mx) @ vx @ r) @ vy.T + my


def relative(anchors):
    a = torch.nn.functional.normalize(anchors, dim=1)
    return lambda z: torch.nn.functional.normalize(z, dim=1) @ a.T


def probe(x, labels, k):
    onehot = torch.nn.functional.one_hot(labels, k).double()
    lam = cv(
        lambda tr, lam: ridge(x[tr], onehot[tr], lam),
        lambda m, te: -float((m(x[te]).argmax(1) == labels[te]).double().sum()),
        len(x),
    )
    m = ridge(x, onehot, lam)
    return lambda z: m(z).argmax(1)


def top1(query, keys, center=None):
    if center is not None:
        query, keys = query - center, keys - center
    q = torch.nn.functional.normalize(query, dim=1)
    k = torch.nn.functional.normalize(keys, dim=1)
    return int(((q @ k.T).argmax(1) == torch.arange(len(q))).sum())


def interval(hits, n):
    lo, hi = clopper_pearson(hits, n, 0.05)
    return {"hits": hits, "n": n, "rate": hits / n, "ci95": [lo / 1e6, hi / 1e6]}


def run_direction(xs_tr, xs_te, yr_tr, yr_te, lab_tr, lab_te, anchors_list, k, retrieval_n):
    native = probe(yr_tr, lab_tr, k)
    native_hits = int((native(yr_te) == lab_te).sum())
    out = {"native_probe": interval(native_hits, len(lab_te)), "methods": {}}
    q, keys = slice(0, retrieval_n), slice(0, retrieval_n)
    for n in anchors_list:
        size = len(xs_tr) if n == "all_train" else min(n, len(xs_tr))
        xa, ya = xs_tr[:size], yr_tr[:size]
        row = {}
        m, lam = fit_map(xa, ya)
        t = m(xs_te)
        row["ridge"] = {
            "lambda": lam,
            "retrieval_top1": interval(top1(t[q], yr_te[keys]), retrieval_n),
            "retrieval_top1_centred_posthoc": interval(
                top1(t[q], yr_te[keys], center=yr_tr.mean(0)), retrieval_n
            ),
            "probe_transfer": interval(int((native(t) == lab_te).sum()), len(lab_te)),
        }
        if size >= min(xs_tr.shape[1], yr_tr.shape[1]):
            p = procrustes(xa, ya)(xs_te)
            row["procrustes"] = {
                "retrieval_top1": interval(top1(p[q], yr_te[keys]), retrieval_n),
                "probe_transfer": interval(int((native(p) == lab_te).sum()), len(lab_te)),
            }
        rx, ry = relative(xa), relative(ya)
        rel_probe = probe(ry(yr_tr), lab_tr, k)
        row["relative"] = {
            "retrieval_top1": interval(top1(rx(xs_te)[q], ry(yr_te)[keys]), retrieval_n),
            "probe_transfer": interval(int((rel_probe(rx(xs_te)) == lab_te).sum()), len(lab_te)),
        }
        out["methods"][str(n)] = {"anchors": size} | row
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    protocol_path = Path(__file__).with_name("latent-hetero-protocol.json")
    protocol_bytes = protocol_path.read_bytes()
    protocol = json.loads(protocol_bytes)
    torch.manual_seed(protocol["seed"])
    started = time.perf_counter()

    rows = corpus(protocol["corpus"]["per_class_cap"])
    texts = [r["text"] for r in rows]
    labels = torch.tensor([FOLDERS.index(r["label"]) for r in rows])
    tr = torch.tensor([r["split"] == "train" for r in rows])
    te = torch.tensor([r["split"] == "test" for r in rows])

    t0 = time.perf_counter()
    mini = embed(MINILM, texts, [-1], torch.float32)[-1]
    mini = torch.nn.functional.normalize(mini, dim=1)
    t1 = time.perf_counter()
    qwen = embed(QWEN, texts, [14, -1], torch.bfloat16)
    t2 = time.perf_counter()

    retrieval_n = min(2000, int(te.sum()))
    anchors = protocol["anchors"]
    k = len(FOLDERS)
    results = {
        "minilm_to_qwen_layer14": run_direction(
            mini[tr],
            mini[te],
            qwen[14][tr],
            qwen[14][te],
            labels[tr],
            labels[te],
            anchors,
            k,
            retrieval_n,
        ),
        "minilm_to_qwen_last": run_direction(
            mini[tr],
            mini[te],
            qwen[-1][tr],
            qwen[-1][te],
            labels[tr],
            labels[te],
            ["all_train"],
            k,
            retrieval_n,
        ),
        "qwen_layer14_to_minilm": run_direction(
            qwen[14][tr],
            qwen[14][te],
            mini[tr],
            mini[te],
            labels[tr],
            labels[te],
            anchors,
            k,
            retrieval_n,
        ),
    }
    primary = results["minilm_to_qwen_layer14"]
    best = primary["methods"]["all_train"]["ridge"]
    chance = 1 / retrieval_n
    majority = max(int((labels[te] == c).sum()) for c in range(k)) / int(te.sum())
    h1 = best["retrieval_top1"]["ci95"][0] > 10 * chance and best["retrieval_top1"]["rate"] >= 0.5

    def h2(row):
        p = row["ridge"]["probe_transfer"]
        return p["rate"] >= 0.8 * primary["native_probe"]["rate"] and p["ci95"][0] > majority

    meeting = [
        primary["methods"][str(n)]["anchors"] for n in anchors if h2(primary["methods"][str(n)])
    ]
    report = {
        "protocol_sha256": sha(protocol_bytes),
        "models": {
            "minilm_sha256": sha_file(MINILM / "model.safetensors"),
            "qwen_sha256": sha_file(QWEN / "model.safetensors"),
            "qwen_revision": (QWEN.parent / "revision.txt").read_text().strip(),
        },
        "packages": {p: version(p) for p in ("torch", "transformers", "safetensors")},
        "device": torch.cuda.get_device_name(0),
        "corpus": {
            "sentences": len(rows),
            "train": int(tr.sum()),
            "test": int(te.sum()),
            "per_label_test": {f: int(((labels == i) & te).sum()) for i, f in enumerate(FOLDERS)},
            "corpus_sha256": sha(
                "\n".join(f"{r['split']}\t{r['label']}\t{r['text']}" for r in rows)
            ),
        },
        "chance_retrieval": chance,
        "majority_test_rate": majority,
        "results": results,
        "verdicts": {
            "H1_retrieval": h1,
            "H2_capability_transfer": h2(primary["methods"]["all_train"]),
            "H3_smallest_anchor_count_meeting_H2": min(meeting) if meeting else None,
        },
        "posthoc_note": "retrieval_top1_centred_posthoc subtracts the receiver train mean before cosine. Not in the frozen protocol: exploratory only.",
        "seconds": {"minilm": t1 - t0, "qwen": t2 - t1, "total": time.perf_counter() - started},
        "non_claims": protocol["non_claims"],
    }
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["verdicts"]), json.dumps(report["corpus"]["per_label_test"]))


if __name__ == "__main__":
    main()
