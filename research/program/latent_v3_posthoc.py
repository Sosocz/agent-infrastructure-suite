"""POST-HOC, exploratory (not in the frozen v3 protocol): the classical baseline v3 forgot.

v3 H2 compared a borrowed head (receiver -> map -> sender head) with a receiver head trained on
256 true labels. The obvious classical alternative is distillation through labels: the sender
labels the same 256 unlabeled anchors and the receiver trains its own head on them. Same data,
same sender knowledge, no map. Also 1-byte "send the answer" per item is already in v3.

Reads only the frozen caches of v3; never re-embeds. Reported apart, labelled post hoc.
"""

import argparse
import json
from itertools import permutations
from pathlib import Path

import torch

from research.program.latent_hetero_v2 import bootstrap, fit_map, folds_of, frozen_corpus, probe
from research.program.latent_v3 import HERE

CACHE = HERE.parents[1] / ".local" / "t79" / "latent"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    protocol = json.loads((HERE / "latent-v3-protocol.json").read_bytes())
    torch.manual_seed(protocol["seed"])
    rows, corpus_sha = frozen_corpus(
        json.loads((HERE / "latent-hetero-v2-protocol.json").read_bytes())
    )
    classes = protocol["corpus"]["classes"]
    files = [r["file"] for r in rows]
    labels = torch.tensor([classes.index(r["label"]) for r in rows])
    tr = torch.tensor([r["split"] == "train" for r in rows])
    te = torch.tensor([r["split"] == "test" for r in rows])
    spaces = {
        n: torch.load(CACHE / f"{n}-{corpus_sha[:16]}.pt").double()
        for n in ("minilm", "qwen14", "gemma")
    }
    k = len(classes)
    te_files = [f for f, t in zip(files, te.tolist(), strict=True) if t]
    tr_files = [f for f, t in zip(files, tr.tolist(), strict=True) if t]
    fold = folds_of(tr_files)
    out = {"post_hoc": True, "corpus_sha256": corpus_sha, "pairs": {}}
    for a, b in permutations(spaces, 2):
        xs_tr, yd_tr, yd_te = spaces[a][tr], spaces[b][tr], spaces[b][te]
        lab_tr, lab_te = labels[tr], labels[te]
        sender = probe(xs_tr, lab_tr, k, fold)
        row = {}
        for n in (256, 1024, int(tr.sum())):
            back = fit_map(yd_tr[:n], xs_tr[:n], fold[:n])[0]
            pseudo = sender(xs_tr[:n])  # the sender labels the unlabeled anchors
            distilled = probe(yd_tr[:n], pseudo, k, fold[:n])
            few = probe(yd_tr[:n], lab_tr[:n], k, fold[:n])
            row[str(n)] = {
                "borrowed_head_via_map": bootstrap(sender(back(yd_te)) == lab_te, te_files),
                "distilled_head_sender_labels": bootstrap(distilled(yd_te) == lab_te, te_files),
                "own_head_true_labels": bootstrap(few(yd_te) == lab_te, te_files),
                "pseudo_label_agreement": float((pseudo == lab_tr[:n]).float().mean()),
            }
        out["pairs"][f"{a}->{b}"] = row
    args.output.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
