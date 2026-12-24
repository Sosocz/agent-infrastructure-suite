"""Sentence vectors with all-MiniLM-L6-v2 (Apache-2.0), read from the local cache, on the processor. Kept in s5/raw, never committed.

uv run --no-project --python 3.12 --with-requirements s5/requirements.txt python s5/embed.py banking77 clinc150
"""

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CACHE = (
    Path.home()
    / ".cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots/1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
)


def vectors(name):
    """(texts, meaning of each, unit vectors)."""
    texts = json.loads((ROOT / f"data/{name}.json").read_text("utf-8"))["texts"]
    rows = [
        (t, y) for y in sorted(texts) for t in texts[y] if not (name == "clinc150" and y == "42")
    ]
    kept = ROOT / f"s5/raw/{name}.npy"
    if not kept.exists():
        import onnxruntime
        from tokenizers import Tokenizer

        tok = Tokenizer.from_file(str(CACHE / "tokenizer.json"))
        tok.enable_truncation(256)
        tok.enable_padding()
        run = onnxruntime.InferenceSession(
            str(CACHE / "onnx/model.onnx"), providers=["CPUExecutionProvider"]
        )
        out = np.zeros((len(rows), 384), np.float32)
        order = sorted(
            range(len(rows)), key=lambda i: len(rows[i][0])
        )  # same lengths together: faster
        for a in range(0, len(rows), 64):
            part = order[a : a + 64]
            got = tok.encode_batch([rows[i][0] for i in part])
            ids, mask = (
                np.array([getattr(g, k) for g in got], np.int64) for k in ("ids", "attention_mask")
            )
            h = run.run(
                None,
                {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)},
            )[0]
            v = (h * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
            out[part] = v / np.linalg.norm(v, axis=1, keepdims=True)
        kept.parent.mkdir(exist_ok=True)
        np.save(kept, out)
    return [t for t, _ in rows], [y for _, y in rows], np.load(kept)


if __name__ == "__main__":
    for n in sys.argv[1:]:
        t, y, v = vectors(n)
        print(n, len(t), len(set(y)), v.shape)
