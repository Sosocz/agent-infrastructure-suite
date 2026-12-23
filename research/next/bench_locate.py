"""Simulation of `locate`: questions needed, false statements, and what breaks it. Real models: s4/collect.py."""

import random
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from common import engine, save

SEED, RUNS, N = 4042026, 240, 24
L = engine("locate")
CASES = {  # stale, most assumed, true rates, declared rates
    "one stale": (1, 3, (0.95, 0.05), (0.95, 0.05)),
    "two stale": (2, 3, (0.95, 0.05), (0.95, 0.05)),
    "three stale": (3, 3, (0.95, 0.05), (0.95, 0.05)),
    "two stale, noisy tasks": (2, 3, (0.8, 0.15), (0.8, 0.15)),
    "two stale, noise declared too low": (2, 3, (0.8, 0.15), (0.95, 0.05)),
    "four stale, three assumed": (4, 3, (0.95, 0.05), (0.95, 0.05)),
}


def one(job):
    case, seed = job
    stale, most, true, declared = CASES[case]
    rng = random.Random(f"{SEED}{case}{seed}")
    bad = set(rng.sample(range(N), stale))
    state, wrong = L.Locate(N, most, *declared), False
    for t in range(1, 121):
        group, _ = state.next_group(N)
        state.see(group, rng.random() < true[0 if bad & set(group) else 1])
        v = state.verdict()
        wrong |= bool(set(v["stale"]) - bad or set(v["fresh"]) & bad)
        if len(v["stale"]) + len(v["fresh"]) == N:
            break
    v, checks, answer = state.verdict(), [], "ask again"
    while answer == "ask again" and len(checks) < 40:
        checks.append(rng.random() < true[0 if bad & set(v["fresh"]) else 1])
        answer = L.confirm(checks, *declared, 0.05)
    return t, wrong, t < 120, len(checks), bool(wrong and answer == "yes"), answer == "yes"


def one_by_one(true, risk, rng, stale):
    """Each memory asked alone, again until its own likelihood ratio settles at risk / N (Wald)."""
    import math

    bound, total = math.log(N / risk), 0
    for i in range(N):
        s = 0.0
        while abs(s) < bound:
            fail = rng.random() < true[0 if i < stale else 1]
            s += math.log(true[0] / true[1]) if fail else math.log((1 - true[0]) / (1 - true[1]))
            total += 1
    return total


def main():
    jobs = [(c, s) for c in CASES for s in range(RUNS)]
    with ProcessPoolExecutor(6) as pool:
        got = list(pool.map(one, jobs, chunksize=10))
    out = {}
    for c, (stale, _, true, _) in CASES.items():
        mine = [g for j, g in zip(jobs, got) if j[0] == c]
        rng = random.Random(f"{SEED}one{c}")
        out[c] = {"tasks": round(mean(g[0] for g in mine), 1), "one_by_one": round(mean(one_by_one(true, 0.05, rng, stale) for _ in range(200)), 1),
                  "a_false_statement": round(mean(g[1] for g in mine), 4), "finished": round(mean(g[2] for g in mine), 4),
                  "check": round(mean(g[3] for g in mine), 1), "false_and_confirmed": round(mean(g[4] for g in mine), 4), "confirmed": round(mean(g[5] for g in mine), 4)}  # fmt: skip
    save(
        "s4_locate", {"data": "synthetic", "memories": N, "runs": RUNS, "risk": 0.05, "cases": out}
    )


if __name__ == "__main__":
    main()
