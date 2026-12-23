"""Latent interoperability v3: three architectures against classical alternatives.

Run from the repository root with the local model environment and a local llama.cpp server:
    E:/AI/Qwen3-Base/.venv/Scripts/python -m research.program.latent_v3 \
        --output research/program/results/t82-latent-v3.json --gemma http://127.0.0.1:8092
Protocol: latent-v3-protocol.json (frozen before any v3 score). Corpus: the v2 snapshot.
"""

import argparse
import json
import statistics
import time
import zlib
from itertools import permutations
from pathlib import Path

import torch

from research.program.latent_hetero import MINILM, QWEN, embed, sha, sha_file
from research.program.latent_hetero_v2 import (
    bootstrap,
    cached,
    fit_map,
    folds_of,
    frozen_corpus,
    gemma_embed,
    mutual_knn,
    probe,
    spearman,
    standard_procrustes,
    top1_hits,
)

HERE = Path(__file__).resolve().parent
GGUF = Path("F:/models/gemma4-heretic/gemma-4-12b-heretic-Q5_K_M.gguf")
RATES = (8, 16, 32, 64, 128)


def knn_map(xa, ya, k=10):
    """Classical nonparametric map: average of the targets of the k nearest source anchors."""
    a = torch.nn.functional.normalize(xa, dim=1)

    def apply(z):
        s = torch.nn.functional.normalize(z, dim=1) @ a.T
        w, i = s.topk(k, dim=1)
        w = torch.softmax(w * 20, dim=1)
        return (w.unsqueeze(-1) * ya[i]).sum(1)

    return apply


def cca_map(xa, ya, reg=1e-3, dims=128):
    """Classical CCA: whiten both sides, align canonical directions, decode into the target."""
    mx, my = xa.mean(0), ya.mean(0)
    xc, yc = xa - mx, ya - my
    n = len(xa)

    def whitener(c):
        cov = c.T @ c / n
        cov += reg * cov.trace() / cov.shape[0] * torch.eye(cov.shape[0], dtype=c.dtype)
        val, vec = torch.linalg.eigh(cov)
        return vec @ torch.diag(val.rsqrt()) @ vec.T, vec @ torch.diag(val.sqrt()) @ vec.T

    wx, _ = whitener(xc)
    wy, uy = whitener(yc)
    u, s, vt = torch.linalg.svd((xc @ wx).T @ (yc @ wy) / n, full_matrices=False)
    d = min(dims, len(s))
    proj = u[:, :d] @ torch.diag(s[:d]) @ vt[:d]
    return lambda z: ((z - mx) @ wx @ proj) @ uy + my


def pca_int8(x_tr, k):
    """Sender codec: PCA to k dims fitted on train, then symmetric int8 per dimension."""
    m = x_tr.mean(0)
    v = torch.linalg.svd(x_tr - m, full_matrices=False)[2][:k].T
    scale = ((x_tr - m) @ v).abs().amax(0).clamp_min(1e-12) / 127

    def codec(z):
        q = torch.clamp(torch.round(((z - m) @ v) / scale), -127, 127)
        return q * scale  # what the receiver reconstructs, in PCA coordinates

    return codec


def deflate(text):
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return len(c.compress(text.encode()) + c.flush())


def pair(src, dst, labels, files, tr, te, k, pool, n_cap=256):
    te_files = [f for f, t in zip(files, te.tolist(), strict=True) if t]
    tr_files = [f for f, t in zip(files, tr.tolist(), strict=True) if t]
    fold = folds_of(tr_files)
    xs_tr, xs_te, yd_tr, yd_te = src[tr], src[te], dst[tr], dst[te]
    lab_tr, lab_te = labels[tr], labels[te]
    native = probe(yd_tr, lab_tr, k, fold)  # receiver head, all labels = text re-encoding
    sender = probe(xs_tr, lab_tr, k, fold)  # sender head = "send the answer"
    out = {
        "text_reencoding_accuracy": bootstrap(native(yd_te) == lab_te, te_files),
        "send_answer_accuracy": bootstrap(sender(xs_te) == lab_te, te_files),
        "mutual_knn_256": mutual_knn(xs_tr[:256], yd_tr[:256]),
        "maps_all_anchors": {},
        "rate_distortion": {},
    }
    maps = {
        "ridge": fit_map(xs_tr, yd_tr, fold)[0],
        "procrustes_standardized": standard_procrustes(xs_tr, yd_tr),
        "knn": knn_map(xs_tr, yd_tr),
        "cca": cca_map(xs_tr, yd_tr),
    }
    for name, m in maps.items():
        t = m(xs_te)
        out["maps_all_anchors"][name] = {
            "retrieval_top1": bootstrap(top1_hits(t[:pool], yd_te[:pool]), te_files[:pool]),
            "probe_transfer": bootstrap(native(t) == lab_te, te_files),
        }
    for r in RATES:
        codec = pca_int8(xs_tr, min(r, xs_tr.shape[1]))
        m = fit_map(codec(xs_tr), yd_tr, fold)[0]
        out["rate_distortion"][str(r)] = {
            "bytes": r,
            "probe_transfer": bootstrap(native(m(codec(xs_te))) == lab_te, te_files),
        }
    # H2: the capability lives in the source; the receiver borrows it through a map fitted on
    # n_cap unlabeled pairs, against its own head trained on the same sentences with labels.
    back = fit_map(yd_tr[:n_cap], xs_tr[:n_cap], fold[:n_cap])[0]
    few = probe(yd_tr[:n_cap], lab_tr[:n_cap], k, fold[:n_cap])
    out["capability_transfer_256"] = {
        "borrowed_head": bootstrap(sender(back(yd_te)) == lab_te, te_files),
        "few_shot_head_same_256_labeled": bootstrap(few(yd_te) == lab_te, te_files),
    }
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--gemma", required=True)
    args = parser.parse_args()
    protocol_bytes = (HERE / "latent-v3-protocol.json").read_bytes()
    protocol = json.loads(protocol_bytes)
    torch.manual_seed(protocol["seed"])
    started = time.perf_counter()
    v2_protocol = json.loads((HERE / "latent-hetero-v2-protocol.json").read_bytes())
    rows, corpus_sha = frozen_corpus(v2_protocol)
    recorded = json.loads((HERE / "results" / "t81-latent-v2.json").read_text(encoding="utf-8"))
    if recorded["corpus"]["snapshot_sha256"] != corpus_sha:
        raise SystemExit("corpus snapshot changed since v2")
    classes = protocol["corpus"]["classes"]
    texts = [r["text"] for r in rows]
    files = [r["file"] for r in rows]
    labels = torch.tensor([classes.index(r["label"]) for r in rows])
    tr = torch.tensor([r["split"] == "train" for r in rows])
    te = torch.tensor([r["split"] == "test" for r in rows])
    spaces = {
        "minilm": cached(
            "minilm",
            corpus_sha,
            lambda: torch.nn.functional.normalize(
                embed(MINILM, texts, [-1], torch.float32)[-1], dim=1
            ),
        ),
        "qwen14": cached(
            "qwen14", corpus_sha, lambda: embed(QWEN, texts, [14], torch.bfloat16)[14]
        ),
    }
    t0 = time.perf_counter()
    spaces["gemma"] = cached("gemma", corpus_sha, lambda: gemma_embed(args.gemma, texts))
    gemma_seconds = time.perf_counter() - t0

    k, pool = len(classes), min(2000, int(te.sum()))
    results = {f"{a}->{b}": None for a, b in permutations(spaces, 2)}
    for name in results:
        a, b = name.split("->")
        results[name] = pair(spaces[a], spaces[b], labels, files, tr, te, k, pool)

    test_texts = [t for t, x in zip(texts, te.tolist(), strict=True) if x]
    budget = statistics.median(deflate(t) for t in test_texts)
    utf8 = statistics.median(len(t.encode()) for t in test_texts)
    h1_pairs, h2_pairs = {}, {}
    for name, r in results.items():
        text = r["text_reencoding_accuracy"]["rate"]
        fits = [
            v["probe_transfer"]["rate"]
            for v in r["rate_distortion"].values()
            if v["bytes"] <= budget
        ]
        h1_pairs[name] = bool(fits) and max(fits) >= 0.95 * text
        c = r["capability_transfer_256"]
        h2_pairs[name] = c["borrowed_head"]["rate"] >= c["few_shot_head_same_256_labeled"]["rate"]
    names = sorted(results)
    align = [results[n]["mutual_knn_256"] for n in names]
    ratio = [
        results[n]["maps_all_anchors"]["ridge"]["probe_transfer"]["rate"]
        / results[n]["text_reencoding_accuracy"]["rate"]
        for n in names
    ]
    rho = spearman(align, ratio)
    perms = [spearman(align, [ratio[i] for i in p]) for p in permutations(range(len(names)))]
    p_value = sum(x >= rho - 1e-12 for x in perms) / len(perms)
    best_retrieval = max(
        (m["retrieval_top1"]["rate"], n, mname)
        for n, r in results.items()
        for mname, m in r["maps_all_anchors"].items()
    )
    report = {
        "protocol_sha256": sha(protocol_bytes),
        "corpus_sha256": corpus_sha,
        "models": {
            "minilm_sha256": sha_file(MINILM / "model.safetensors"),
            "qwen_sha256": sha_file(QWEN / "model.safetensors"),
            "gemma_gguf_sha256": sha_file(GGUF),
            "llama_cpp_build": "b13171",
        },
        "dimensions": {n: s.shape[1] for n, s in spaces.items()},
        "bytes": {"median_deflate_test_sentence": budget, "median_utf8_test_sentence": utf8},
        "results": results,
        "h3": {
            "pairs": names,
            "mutual_knn_256": align,
            "ridge_transfer_ratio": ratio,
            "spearman": rho,
            "exact_permutation_p": p_value,
        },
        "verdicts": {
            "H1_latent_message_matches_text_at_equal_bytes": sum(h1_pairs.values()) >= 4,
            "H1_pairs": h1_pairs,
            "H2_borrowed_head_beats_256_labels": sum(h2_pairs.values()) >= 4,
            "H2_pairs": h2_pairs,
            "H3_alignment_predicts_transfer": rho >= 0.6,
            "H4_retrieval_at_least_half": best_retrieval[0] >= 0.5,
            "H4_best": list(best_retrieval),
        },
        "seconds": {"gemma_embedding": gemma_seconds, "total": time.perf_counter() - started},
        "non_claims": protocol["non_claims"],
    }
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["verdicts"]))


if __name__ == "__main__":
    main()
