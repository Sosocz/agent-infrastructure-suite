"""Does an agent fluctuate more slowly before its memory collapses? Criterion in s4/PROTOCOLE.md.

Critical slowing down: near a tipping point, a system recovers more slowly, so variance and autocorrelation rise
(Scheffer and others 2009). Run with s4/requirements.txt: python bench_slowing.py
"""

from concurrent.futures import ProcessPoolExecutor
from statistics import mean, median

import numpy as np
from bench_equilibrium import MEMORY, answer, world
from common import save

STEADY, DECLINE, BLOCK, WINDOW, RUNS, SHARE = 1500, 1500, 25, 20, 40, 0.4


def signals(right):
    """One value per block, once the window is full. All rise when things get worse."""
    m = np.array(right).reshape(-1, BLOCK).mean(axis=1)
    out = {"variance": [], "autocorrelation": [], "rolling mean": [], "rolling mean, 4 blocks": []}
    x = np.arange(WINDOW)
    for k in range(WINDOW, len(m) + 1):
        w = m[k - WINDOW : k]
        rest = w - np.polyval(np.polyfit(x, w, 1), x)
        spread = float((rest**2).mean())
        out["variance"].append(spread)
        out["autocorrelation"].append(
            float((rest[1:] * rest[:-1]).mean() / spread) if spread else 0.0
        )
        out["rolling mean"].append(1 - float(w.mean()))
        out["rolling mean, 4 blocks"].append(1 - float(w[-4:].mean()))
    return out


def one(job):
    name, kind, seed = job
    codes, sim, rng = world(name, f"slowing{kind}{seed}")
    np.fill_diagonal(sim, -1)
    near = np.argsort(-sim, axis=1, kind="stable")
    order = rng.sample(range(len(codes)), len(codes))
    stored, right = {i: codes[i] for i in order[:MEMORY]}, []
    for t in range(STEADY + DECLINE):
        i = order[(MEMORY + t) % len(order)]
        stored.pop(i, None)
        got = answer(stored, near[i], rng)
        right.append(got == codes[i])
        v = SHARE if kind != "decline" or t < STEADY else SHARE * (1 - (t - STEADY) / DECLINE)
        stored[i] = codes[i] if rng.random() < v else got
        while len(stored) > MEMORY:
            stored.pop(next(iter(stored)))
    return name, kind, signals(right), mean(right[STEADY - 500 : STEADY]), mean(right[-250:])


def main():
    kinds = ("tune", "steady", "decline")
    jobs, sets = (
        [(n, k, s) for n in ("banking77", "clinc150") for k in kinds for s in range(RUNS)],
        {},
    )
    with ProcessPoolExecutor(5) as pool:
        got = list(pool.map(one, jobs, chunksize=4))
    first = (
        STEADY // BLOCK - WINDOW + 1
    )  # signals before the decline starts are set aside in the delays
    for name in ("banking77", "clinc150"):
        by = {k: [g for g in got if g[:2] == (name, k)] for k in kinds}
        rows = {}
        for s in by["tune"][0][2]:
            limit = sorted(max(g[2][s]) for g in by["tune"])[int(0.95 * RUNS) - 1]
            when = [
                next((k + 1 for k, x in enumerate(g[2][s][first:]) if x > limit), None)
                for g in by["decline"]
            ]
            rows[s] = {
                "false_alarms": round(mean(max(g[2][s]) > limit for g in by["steady"]), 4),
                "found": round(mean(w is not None for w in when), 4),
                "median_tasks_after_the_start": median(
                    (w or DECLINE // BLOCK) * BLOCK for w in when
                ),
            }
        sets[name] = {"signals": rows, "success_before": round(mean(g[3] for g in by["decline"]), 4), "success_at_the_end": round(mean(g[4] for g in by["decline"]), 4)}  # fmt: skip
    holds = any(all(o["signals"][k]["median_tasks_after_the_start"] + 50 <= o["signals"]["rolling mean"]["median_tasks_after_the_start"] for o in sets.values()) for k in ("variance", "autocorrelation"))  # fmt: skip
    save(
        "s4_slowing",
        {
            "data": "real",
            "source": "Banking77 and CLINC150, codes replaced",
            "runs": RUNS,
            "sets": sets,
            "supported": holds,
        },
    )


if __name__ == "__main__":
    main()
