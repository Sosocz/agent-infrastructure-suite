"""How far can the key-value cache of a real model be compressed before its next token changes?

Protocol: s2/PROTOCOLE.md, section 7. Local Qwen3-0.6B-Base, real files of this repository, no download.
Quantisation follows KIVI (keys per channel, values per token, asymmetric), written from the paper. Nothing new there:
the question is whether Frontier picks a setting whose promise holds on new files, and on a folder never used.

<venv with torch>/python bench_kv.py
"""

import random
import subprocess
from statistics import mean

import torch
from common import HERE, engine, save
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL, SEED, WINDOW = "E:/AI/Qwen3-Base/model", 910023, 320
BITS, LIMITS, DELTA = (8, 6, 5, 4, 3, 2), (0.05, 0.1, 0.2), 0.05
RESERVED = ("apps/", "sdk/")  # another language, another style


def texts(tok):
    root = HERE.parents[1]
    names = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    out = []
    for name in names:
        if name.endswith((".py", ".md", ".ts", ".tsx")):
            ids = tok(root.joinpath(name).read_text(encoding="utf-8", errors="ignore"))["input_ids"]
            if len(ids) > WINDOW:  # one window per file, so that units are different files
                at = random.Random(f"{SEED}{name}").randrange(len(ids) - WINDOW)
                out.append((name, ids[at : at + WINDOW]))
    return out


def squeeze(x, bits, dim):
    low, high = x.amin(dim, keepdim=True), x.amax(dim, keepdim=True)
    step = (high - low).clamp_min(1e-8) / (2**bits - 1)
    return ((x - low) / step).round() * step + low


@torch.inference_mode()
def losses(model, batch):
    ids = torch.tensor(batch, device="cuda")
    cache = model(ids[:, :-1], use_cache=True, logits_to_keep=1).past_key_values
    clean = [(layer.keys, layer.values) for layer in cache.layers]

    def answer(bits):
        for layer, (k, v) in zip(cache.layers, clean):
            # shape: batch, heads, tokens, channels
            layer.keys = squeeze(k, bits, 2) if bits else k
            layer.values = squeeze(v, bits, 3) if bits else v
        return model(ids[:, -1:], past_key_values=cache, use_cache=True).logits[:, -1].argmax(-1)

    truth = answer(0)
    assert torch.equal(truth, answer(0))
    return torch.stack([(answer(b) != truth) for b in BITS]).int().T.tolist()


def trial(e, units, test, limit, rule):
    rows = [list(c) for c in zip(*units)]
    if rule == "frontier":
        k = e.frontier(rows, limit, DELTA)["chosen"]
    else:  # cheapest setting whose observed rate is under the limit
        ok = [i for i, r in enumerate(rows) if mean(r) <= limit]
        k = ok[-1] if ok else None
    return None if k is None else (BITS[k], mean(u[k] for u in test))


def main():
    tok = AutoTokenizer.from_pretrained(MODEL, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(
        MODEL, dtype=torch.bfloat16, device_map="cuda", local_files_only=True
    )
    data = texts(tok)
    got = []
    for i in range(0, len(data), 16):
        got += losses(model, [w for _, w in data[i : i + 16]])
    home = [g for (n, _), g in zip(data, got) if not n.startswith(RESERVED)]
    away = [g for (n, _), g in zip(data, got) if n.startswith(RESERVED)]
    e, rng, out = engine("frontier"), random.Random(SEED), {}
    for limit in LIMITS:
        for rule in ("frontier", "observed_rate"):
            runs = []
            for _ in range(400):
                mix = rng.sample(home, len(home))
                half = len(home) // 2
                near, far = (
                    trial(e, mix[:half], mix[half:], limit, rule),
                    trial(e, mix[:half], away, limit, rule),
                )
                runs.append((near, far))
            said = [r for r in runs if r[0]]
            out.setdefault(str(limit), {})[rule] = {
                "answers": len(said) / len(runs),
                "mean_bits": round(mean(r[0][0] for r in said), 2) if said else None,
                "promise_broken_new_files": round(
                    sum(r[0][1] > limit for r in said) / len(runs), 4
                ),
                "promise_broken_reserved_folders": round(
                    sum(r[1][1] > limit for r in said) / len(runs), 4
                ),
            }
    save(
        "s2_kv",
        {
            "data": "real",
            "model": "Qwen3-0.6B-Base, bfloat16, local",
            "loss": "the next token differs from the one chosen with the uncompressed cache",
            "context_tokens": WINDOW - 1,
            "files": {"home": len(home), "reserved": len(away)},
            "settings_bits": BITS,
            "changed": {
                "home": [round(mean(c), 4) for c in zip(*home)],
                "reserved": [round(mean(c), 4) for c in zip(*away)],
            },
            "limits": out,
            "note": "halves are drawn again from the same files: the new-file rate is measured on a finite half, "
            "its own noise is counted against the promise",
        },
    )


if __name__ == "__main__":
    main()
