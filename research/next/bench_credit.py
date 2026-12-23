"""Section E1 of s3/PROTOCOLE.md. python bench_credit.py: simulation with a known law, then the local model if collected.

Simulation: 12 items, 4 topics. Per topic: one right rule, one copy of it for two topics, one outdated rule, one
unrelated note. The memory proposes the items of the topic. Hard topics fail more often whatever is shown.
"""

import random
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from common import engine, save

SEED, ALPHA, REPEATS = 730017, 0.05, 120
e = engine("credit")
TOPICS = {
    "t0": ("right0", "copy0", "old0"),
    "t1": ("right1", "copy1", "note1"),
    "t2": ("right2", "old2", "note2"),
    "t3": ("right3", "note3", "old3"),
}
BASE = {"t0": 0.05, "t1": 0.3, "t2": 0.15, "t3": 0.05}
KIND = {i: i[:-1] for items in TOPICS.values() for i in items}
WANTED = {"right": "helps", "copy": "helps", "old": "harms", "note": "open"}


def chance(topic, shown):
    """Probability of success. A right rule or its copy gives 0.9, an outdated rule next to it halves it."""
    kinds = {KIND[i] for i in shown}
    p = 0.9 if kinds & {"right", "copy"} else BASE[topic]
    return p * (0.45 if "old" in kinds else 1)


def truth(item, q=0.5):
    """Exact effect of an item under independent draws of the others."""
    topic = next(t for t, items in TOPICS.items() if item in items)
    others = [i for i in TOPICS[topic] if i != item]
    total = 0.0
    for mask in range(2 ** len(others)):
        shown = [o for b, o in enumerate(others) if mask >> b & 1]
        w = q ** len(shown) * (1 - q) ** (len(others) - len(shown))
        total += w * (chance(topic, [*shown, item]) - chance(topic, shown))
    return total


TRUE = {i: truth(i) for i in KIND}


def judge(verdicts):
    right = mean(verdicts[i] == WANTED[KIND[i]] for i in KIND)
    false = [
        i
        for i in KIND
        if verdicts[i] == "helps" and TRUE[i] <= 1e-9 or verdicts[i] == "harms" and TRUE[i] >= -1e-9
    ]
    return {
        "well_classified": right,
        "any_false_verdict": bool(false),
        "useful_item_removed": mean(
            verdicts[i] == "harms" or verdicts[i] == "useless"
            for i in KIND
            if KIND[i] in ("right", "copy")
        ),
        "outdated_item_found": mean(verdicts[i] in ("harms",) for i in KIND if KIND[i] == "old"),
    }


def randomised(rng, calls):
    log = []
    for _ in range(calls):
        topic = rng.choice(list(TOPICS))
        shown = {i: rng.random() < 0.5 for i in TOPICS[topic]}
        y = int(rng.random() < chance(topic, [i for i, a in shown.items() if a]))
        log.append({"y": y, "shown": shown, "q": 0.5})
    got = e.credit(log, ALPHA, 0.5)["items"]
    ok = all(got[i]["at_least"] <= TRUE[i] <= got[i]["at_most"] for i in got)
    return (
        {i: got[i]["verdict"] if i in got else "open" for i in KIND},
        ok,
        mean(r["y"] for r in log),
    )


def replay(rng, calls):
    """Leave one out: the same task with all items, then without one. Exact sign test per item, shared risk."""
    each = calls // (len(KIND) + len(TOPICS))
    out = {}
    for topic, items in TOPICS.items():
        whole = [int(rng.random() < chance(topic, items)) for _ in range(each)]
        for item in items:
            without = [
                int(rng.random() < chance(topic, [i for i in items if i != item]))
                for _ in range(each)
            ]
            won = sum(a > b for a, b in zip(whole, without))
            lost = sum(a < b for a, b in zip(whole, without))
            out[item] = sign(won, lost)
    return out


def sign(won, lost):
    from math import comb

    n, top = won + lost, max(won, lost)
    p = sum(comb(n, k) for k in range(top, n + 1)) / 2**n if n else 1.0
    return "open" if p > ALPHA / (2 * len(KIND)) else "helps" if won > lost else "harms"


def observed(rng, calls):
    """No chance: the memory shows an item when a noisy likeness is high, more often on easy tasks. Success rates compared."""
    seen = {i: ([], []) for i in KIND}
    for _ in range(calls):
        topic, easy = rng.choice(list(TOPICS)), rng.random() < 0.5
        shown = [i for i in TOPICS[topic] if rng.random() < (0.8 if easy else 0.3)]
        p = chance(topic, shown)
        y = int(rng.random() < (min(1, p + 0.35) if easy else p * 0.7))
        for i in TOPICS[topic]:
            seen[i][i in shown].append(y)
    out = {}
    for i, (off, on) in seen.items():
        gap = mean(on or [0]) - mean(off or [0])
        spread = (0.25 / max(1, len(on)) + 0.25 / max(1, len(off))) ** 0.5
        out[i] = "open" if abs(gap) < 2.87 * spread else "helps" if gap > 0 else "harms"
    return out


def job(args):
    calls, seed = args
    rng = random.Random(f"{SEED}:{calls}:{seed}")
    verdicts, ok, success = randomised(rng, calls)
    return {
        "random_showing": judge(verdicts)
        | {"all_intervals_right": ok, "success_during_use": success},
        "leave_one_out_replay": judge(replay(rng, calls)),
        "success_rate_when_shown": judge(observed(rng, calls)),
    }


if __name__ == "__main__":
    sizes = (200, 400, 800, 1600, 3200)
    with ProcessPoolExecutor(5) as pool:
        jobs = [(c, s) for c in sizes for s in range(REPEATS)]
        got = list(zip(jobs, pool.map(job, jobs, chunksize=8)))
    out = {}
    for c in sizes:
        rows = [r for (n, _), r in got if n == c]
        out[f"{c} calls"] = {
            m: {k: round(mean(float(r[m][k]) for r in rows), 4) for k in rows[0][m]}
            for m in rows[0]
        }
    everything = mean(chance(t, items) for t, items in TOPICS.items())
    best = mean(chance(t, [i for i in items if KIND[i] != "old"]) for t, items in TOPICS.items())
    result = {
        "success_when_everything_is_shown": round(everything, 4),
        "success_without_outdated_items": round(best, 4),
    } | {
        "synthetic": out,
        "true_effects": {i: round(x, 4) for i, x in TRUE.items()},
        "alpha": ALPHA,
    }
    save("s3_credit", result)
