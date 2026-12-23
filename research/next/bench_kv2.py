"""Sections A1 and A2 of s3/PROTOCOLE.md: which way to shrink the key-value cache, at equal bytes, with a promise?

Local Qwen3-0.6B-Base, real files of this repository. Written from the papers: KIVI (keys per channel, values per
token), attention-scored eviction in the manner of SnapKV, structural protection of both ends, one mid-depth layer as
the only judge.

<venv with torch>/python bench_kv2.py collect | score
"""

import json
import math
import random
import subprocess
import sys
from statistics import mean

from common import HERE, engine, save

MODEL, SEED, WINDOW, AHEAD = "E:/AI/Qwen3-Base/model", 730017, 1024, 8
SHARES = (0.5, 0.375, 0.25, 0.1875, 0.125)  # of the bytes of the 16-bit cache
LIMITS, DELTA, RESERVED = (0.05, 0.1, 0.2), 0.05, ("apps/", "sdk/")
JUDGES = ("own_layer", "mid_depth", "recent", "random")
RAW = HERE / "data" / "kv-local.json"


def bits(x, n, dim):
    low, high = x.amin(dim, keepdim=True), x.amax(dim, keepdim=True)
    step = (high - low).clamp_min(1e-8) / (2**n - 1)
    return ((x - low) / step).round() * step + low


def configurations():
    """name -> (share of tokens kept, bits, judge). Bytes of scales and indices are not counted for any family."""
    out = {}
    for s in SHARES:
        out[f"bits:{s}"] = (1.0, round(16 * s), None)
        out |= {f"{j}:{s}": (s, 16, j) for j in JUDGES}
        if 16 * s * 2 <= 8:
            out[f"half_and_bits:{s}"] = (0.5, round(32 * s), "own_layer")
    return out


def collect():
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(MODEL, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(
        MODEL,
        dtype=torch.bfloat16,
        device_map="cuda",
        local_files_only=True,
        attn_implementation="eager",
    )
    install(model)
    root, rows, setups = HERE.parents[1], [], configurations()
    names = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    for name in names:
        if not name.endswith((".py", ".md", ".ts", ".tsx")):
            continue
        ids = tok(root.joinpath(name).read_text(encoding="utf-8", errors="ignore"))["input_ids"]
        if len(ids) <= WINDOW:
            continue
        at = random.Random(f"{SEED}{name}").randrange(len(ids) - WINDOW)
        rows.append({"file": name, **one(torch, model, ids[at : at + WINDOW], setups, name)})
    RAW.write_text(
        json.dumps({"setups": setups, "rows": rows}) + "\n", encoding="utf-8", newline="\n"
    )
    print(len(rows), "files")


def one(torch, model, ids, setups, name):
    """The prompt fills the cache. The last token is then read again and the next ones are generated greedily.

    Every configuration is one element of a batch. The first two elements keep the full cache: they must agree.
    """
    with torch.inference_mode():
        x = torch.tensor([ids], device="cuda")
        full = model(x[:, :-1], use_cache=True, output_attentions=True, logits_to_keep=1)
        cache, n = full.past_key_values, len(ids) - 1
        # the last 32 tokens of the prompt vote for the tokens to keep
        votes = torch.stack([a[0, :, -32:, :].float().mean((0, 1)) for a in full.attentions])
        del full
        noise = torch.rand(n, generator=torch.Generator().manual_seed(SEED + len(name))).cuda()
        judges = {
            "own_layer": votes,
            "mid_depth": votes[len(votes) * 6 // 10].expand_as(votes),
            "recent": torch.arange(n, device="cuda").float().expand_as(votes),
            "random": noise.expand_as(votes),
        }
        todo = [(1.0, 16, None)] * 2 + list(setups.values())
        masks = torch.zeros(len(votes), len(todo), 1, 1, n, dtype=torch.bfloat16, device="cuda")
        for j, (keep, _, judge) in enumerate(todo):
            if judge:
                k = round(n * keep)
                guard = max(1, k // 10)  # a tenth of what is kept is protected at each end
                score = judges[judge].clone()
                score[:, :guard] = score[:, -guard:] = math.inf
                lost = torch.ones_like(score, dtype=torch.bool).scatter_(
                    1, score.topk(k, dim=1).indices, False
                )
                masks[:, j, 0, 0].masked_fill_(lost, torch.finfo(torch.bfloat16).min)
        for layer in cache.layers:
            k_, v_ = layer.keys, layer.values
            done = {w: (bits(k_, w, 2), bits(v_, w, 3)) for w in {w for _, w, _ in todo if w < 16}}
            done[16] = (k_, v_)
            layer.keys = torch.cat([done[w][0] for _, w, _ in todo])
            layer.values = torch.cat([done[w][1] for _, w, _ in todo])
        hide["mask"] = masks
        token, said, sure = x[:, -1:].expand(len(todo), 1), [], None
        for step in range(AHEAD):
            position = torch.tensor([n + step], device="cuda")
            logits = model(
                token, past_key_values=cache, use_cache=True, cache_position=position, position_ids=position[None]
            ).logits[:, -1].float()  # fmt: skip
            if sure is None:
                top = logits.softmax(-1).topk(2).values
                sure = (top[:, 0] - top[:, 1]).tolist()
            token = logits.argmax(-1, keepdim=True)
            said.append(token[:, 0].tolist())
        hide["mask"] = None
        said = list(zip(*said))
        truth = said[0]
        return {
            "twin": [int(said[1][0] != truth[0]), int(said[1] != truth)],
            "got": {
                key: [int(a[0] != truth[0]), int(a != truth), round(q, 5)]
                for key, a, q in zip(setups, said[2:], sure[2:])
            },
        }


hide = {"mask": None}


def install(model):
    """Hides the evicted tokens of each layer, for each element of the batch."""
    for i, layer in enumerate(model.model.layers):

        def hook(module, args, kwargs, i=i):
            if hide["mask"] is not None:
                evicted = hide["mask"][i]
                size = kwargs["past_key_values"].layers[i].keys.shape[2] + 1
                full = evicted.new_zeros(*evicted.shape[:3], size)
                full[..., : evicted.shape[-1]] = evicted
                kwargs["attention_mask"] = full
            return args, kwargs

        layer.self_attn.register_forward_pre_hook(hook, with_kwargs=True)


# ---------------------------------------------------------------- choices on calibration files
def share(name):
    return float(name.split(":")[1])


def walk(e, units, names, position, limit, delta):
    """Frontier on one family, from the largest cache to the smallest."""
    got = e.frontier([[u[n][position] for u in units] for n in names], limit, delta)["chosen"]
    return None if got is None else names[got]


def piloted(e, units, families, position, limit):
    """A third of the calibration files only fixes one list for all families: at each size, the family that lost least.
    The list is then walked once, at the full level, on the other files."""
    pilot, rest = units[: len(units) // 3], units[len(units) // 3 :]
    line = []
    for s in SHARES:
        names = [n for ns in families.values() for n in ns if share(n) == s]
        line.append(min(names, key=lambda n: sum(u[n][position] for u in pilot)))
    return walk(e, rest, line, position, limit, DELTA)


def routed(e, units, name, position, limit, delta):
    """Cheapest confidence threshold under which the full cache is read again, certified. None: always read again."""
    steps = [1.01, 0.95, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.0]
    rows = [[int(u[name][position] and u[name][2] >= t) for u in units] for t in steps]
    got = e.frontier(rows, limit, delta)["chosen"]
    return steps[got or 0]


def cost(units, name, threshold):
    """Bytes read, as a share of the full cache: the small one always, the full one when it is read again."""
    return mean(share(name) + (u[name][2] < threshold) for u in units)


def score():
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    rows, e = raw["rows"], engine("frontier")
    home = [r["got"] for r in rows if not r["file"].startswith(RESERVED)]
    away = [r["got"] for r in rows if r["file"].startswith(RESERVED)]
    families = {}
    for n in raw["setups"]:
        families.setdefault(n.split(":")[0], []).append(n)
    out = {}
    for position, loss in ((0, "next_token"), (1, "next_8_tokens")):
        for limit in LIMITS:
            rng, runs = random.Random(SEED), []
            for _ in range(200):
                mix = rng.sample(home, len(home))
                learn, test = mix[: len(mix) // 2], mix[len(mix) // 2 :]
                part = DELTA / len(families)
                found = {f: walk(e, learn, ns, position, limit, part) for f, ns in families.items()}
                able = [n for n in found.values() if n]
                pick = min(able, key=share) if able else None
                alone = {
                    f: walk(e, learn, ns, position, limit, DELTA) for f, ns in families.items()
                }
                row = {"certified_choice": pick} | {f"only_{f}": n for f, n in alone.items()}
                seen = [
                    n
                    for ns in families.values()
                    for n in ns
                    if mean(u[n][position] for u in learn) <= limit
                ]
                row["pilot_then_one_walk"] = piloted(e, learn, families, position, limit)
                row["observed_rate"] = min(seen, key=share) if seen else None
                got = {
                    k: (
                        share(n),
                        mean(u[n][position] for u in test),
                        mean(u[n][position] for u in away),
                    )
                    if n
                    else (1.0, 0.0, 0.0)
                    for k, n in row.items()
                }
                if (
                    position == 0
                ):  # one reading of the cache: the fallback is defined for the next token
                    options = [
                        (n, routed(e, learn, n, position, limit, DELTA / len(raw["setups"])))
                        for n in raw["setups"]
                    ]
                    n, t = min(options, key=lambda o: cost(learn, *o))
                    if cost(learn, n, t) >= 1:
                        got["certified_fallback"] = (1.0, 0.0, 0.0)
                    else:
                        wrong = lambda group, n=n, t=t, position=position: mean(
                            u[n][position] and u[n][2] >= t for u in group
                        )
                        got["certified_fallback"] = (cost(test, n, t), wrong(test), wrong(away))
                runs.append(got)
            out.setdefault(loss, {})[str(limit)] = {
                k: {
                    "bytes_read": round(mean(r[k][0] for r in runs), 4),
                    "promise_broken_new_files": round(mean(r[k][1] > limit for r in runs), 4),
                    "promise_broken_reserved_folders": round(
                        mean(r[k][2] > limit for r in runs), 4
                    ),
                }
                for k in runs[0]
            }
    save("s3_kv", {
        "data": "real", "model": "Qwen3-0.6B-Base, bfloat16, local", "context_tokens": WINDOW - 1,
        "files": {"home": len(home), "reserved": len(away)},
        "same_cache_twice": {"next_token": mean(r["twin"][0] for r in rows), "next_8_tokens": mean(r["twin"][1] for r in rows)},
        "changed": {
            loss: {
                f"{s:.2%} of the bytes": {f: round(mean(u[f"{f}:{s}"][p] for u in home), 4) if f"{f}:{s}" in raw["setups"] else None for f in families}
                for s in SHARES
            }
            for p, loss in ((0, "next_token"), (1, "next_8_tokens"))
        },
        "choices": out,
        "note": "scales of the quantiser and indices of the kept tokens are not counted in the bytes",
    })  # fmt: skip


if __name__ == "__main__":
    {"collect": collect, "score": score}[sys.argv[1]]()
