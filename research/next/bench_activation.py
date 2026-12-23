"""A1 of s4/PROTOCOLE.md (exploratory): must every engine run on every task?

Reads the chain of C1. Contribution of each piece, interactions two by two, full chain against conditional chain, and a
second look asked only when the memories disagree. Run with s4/requirements.txt: python bench_activation.py
"""

import json
import random
import sys
from itertools import combinations, product
from statistics import mean

from common import HERE, save

sys.path.insert(0, str(HERE / "s4"))
from collect import world

SEED, BLOCK, DRAWS = 4042026, 25, 2000
PIECES = {"M": "nearest memories", "V": "second look", "C": "learned rule", "K": "alarm"}


def interval(values):
    s = sorted(values)
    return {"from": round(s[int(0.025 * len(s))], 4), "to": round(s[int(0.975 * len(s)) - 1], 4)}


def replay(name, steps, change=150):
    """Same draw as collect.chain, arm M---. Per task: did six of the eight memories shown agree, and where was the right code?"""
    _, truth, codes, near, rng = world(name, "chain0")
    moved = rng.sample(range(len(codes)), 6)
    after = {a: b for a, b in zip(moved, moved[1:] + moved[:1])}
    now = lambda i, t: after.get(truth[i], truth[i]) if t >= change else truth[i]
    revealed, stored, sure, place = [rng.random() < 0.5 for _ in range(steps)], {}, [], []
    for t in range(steps):
        shown = [j for j in near[t] if j in stored][:8]
        votes = [stored[j] for j in shown]
        sure.append(bool(votes) and max(map(votes.count, votes)) >= 6)
        good, old = (
            votes.count(now(t, t)),
            sum(truth[j] == truth[t] and stored[j] != now(t, t) for j in shown),
        )
        if good:
            place.append("shown, with outdated ones" if old >= good else "shown")
        elif old:
            place.append("only outdated ones shown")
        else:
            place.append("in memory, not shown" if now(t, t) in stored.values() else "never seen")
        if revealed[t]:
            stored[t] = now(t, t)
    return sure, place


def study(d, name):
    arms = {x["arm"]: x["rows"] for x in d}
    n = len(arms["----"])
    right, paid = ({a: [r[k] for r in rows] for a, rows in arms.items()} for k in (0, 1))
    rng = random.Random(SEED)
    draws = [[i for b in rng.choices(range(n // BLOCK), k=n // BLOCK) for i in range(b * BLOCK, (b + 1) * BLOCK)] for _ in range(DRAWS)]  # fmt: skip
    key = lambda on: "".join(c if c in on else "-" for c in "MVCK")
    grid = ["".join(c for c, u in zip("MVCK", w) if u) for w in product((0, 1), repeat=4)]

    def signed(pieces, table):
        """Per task, the contrast of these pieces: mean over the settings of the others."""
        sign = lambda on: (-1) ** sum(p not in on for p in pieces)
        cells = 2 ** (4 - len(pieces))
        return [sum(sign(on) * table[key(on)][t] for on in grid) / cells for t in range(n)]

    def told(gap, digits=4):
        return {
            "value": round(mean(gap), digits),
            **interval([mean(gap[i] for i in p) for p in draws]),
        }

    pieces = {
        PIECES[p]: {"success": told(signed(p, right)), "tokens": told(signed(p, paid), 1)}
        for p in "MVCK"
    }
    pairs = {
        f"{PIECES[a]} and {PIECES[b]}": told(signed(a + b, right))
        for a, b in combinations("MVCK", 2)
    }
    cell = lambda a: {"success": round(mean(right[a]), 4), "tokens_per_task": round(mean(paid[a]), 1), "tokens_per_right_task": round(sum(paid[a]) / max(1, sum(right[a])), 1)}  # fmt: skip
    full, some = cell("MVCK"), cell("M-Ck")
    lost = told([a - b for a, b in zip(right["MVCK"], right["M-Ck"])])
    saved = 1 - some["tokens_per_task"] / full["tokens_per_task"]
    # second look: the two arms hold the same memories, so the answers are paired
    sure, place = replay(name, n)
    mixed = [(right["M---"][t], paid["M---"][t]) if sure[t] else (right["MV--"][t], paid["MV--"][t]) for t in range(n)]  # fmt: skip
    looks = {
        "never": {"success": round(mean(right["M---"]), 4), "tokens": round(mean(paid["M---"]), 1)},
        "when memories disagree": {"success": round(mean(r for r, _ in mixed), 4), "tokens": round(mean(p for _, p in mixed), 1)},
        "always": {"success": round(mean(right["MV--"]), 4), "tokens": round(mean(paid["MV--"]), 1)},
    }  # fmt: skip
    return {
        "arms": {
            "Memories only": cell("M---"),
            "Every engine, always": full,
            "Each engine when needed": some,
            "Full chain, repeated": cell("MVCK again"),
        },
        "pieces": pieces,
        "interactions": pairs,
        "conditional_against_full": {"success_lost": lost, "tokens_saved": round(saved, 4)},
        "A1": {"criterion_met": lost["value"] <= 0.02 and saved >= 0.3},
        "second_look": looks,
        "where_was_the_right_code": {
            p: {
                "tasks": place.count(p),
                "success": round(mean(r for r, q in zip(right["M---"], place) if q == p), 4),
                "share_of_failures": round(
                    sum(1 - r for r, q in zip(right["M---"], place) if q == p)
                    / max(1, n - sum(right["M---"])),
                    4,
                ),
            }
            for p in (
                "shown",
                "shown, with outdated ones",
                "only outdated ones shown",
                "in memory, not shown",
                "never seen",
            )
            if p in place
        },
        "tasks_where_memories_agree": round(mean(sure), 4),
        "cut_or_unread": sum(r[3] + r[5] for rows in arms.values() for r in rows),
    }


def main():
    out = {}
    for path in sorted((HERE / "data").glob("s4-chain-*-0.json")):
        _, _, model, name, _ = path.stem.split("-")
        out[f"{model}, {name}"] = study(json.loads(path.read_text("utf-8")), name)
    save("s4_activation", {"data": "model", "source": "Banking77 (CC-BY-4.0) and CLINC150 (CC-BY-3.0), codes replaced; half of the way, six codes change", "series": out})  # fmt: skip


if __name__ == "__main__":
    main()
