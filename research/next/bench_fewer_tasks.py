"""F1 and F2 of s6/PROTOCOLE.md: score an agent on 20 tasks instead of 89. Public runs of Terminal-Bench 2.0, no model called.

The agent scored, and every agent of its family, are left out when the difficulty of the tasks is learned.
"""

import random
from collections import defaultdict
from itertools import pairwise
from statistics import mean

from bench_portfolio import family, table
from common import save

SEED, REPEATS, SIZES = 6062026, 200, (10, 20, 30, 40, 60)


def strata(order, k, rng):
    """One task drawn in each of k slices of the list sorted by difficulty."""
    n = len(order)
    cuts = [round(i * n / k) for i in range(k + 1)]
    return [rng.choice(order[a:b]) for a, b in pairwise(cuts)]


def main():
    cells, tasks = table()
    rng = random.Random(SEED)
    level = {a: {t: mean(y for y, _ in by[t]) for t in tasks} for a, by in cells.items()}
    error = defaultdict(lambda: defaultdict(list))  # (method, k) -> family -> absolute errors
    for a, by in cells.items():
        others = [b for b in cells if family(b) != family(a)]
        known = {t: mean(level[b][t] for b in others) for t in tasks}
        order, base, true = (
            sorted(tasks, key=known.get),
            mean(known.values()),
            mean(level[a].values()),
        )
        for k in SIZES:
            for _ in range(REPEATS):
                once = lambda t, by=by: rng.choice(by[t])[0]
                drawn = [(once(t), known[t]) for t in rng.sample(tasks, k)]
                spread = [(once(t), known[t]) for t in strata(order, k, rng)]
                plain = lambda rows: mean(y for y, _ in rows)
                fixed = lambda rows, base=base: base + mean(y - d for y, d in rows)
                for name, said in (("at random", plain(drawn)), ("at random, corrected", fixed(drawn)), ("by difficulty", plain(spread)), ("by difficulty, corrected", fixed(spread))):  # fmt: skip
                    error[name, k][family(a)].append(abs(said - true))
    whole = {key: mean(x for v in by.values() for x in v) for key, by in error.items()}

    def cut(key, against):
        """1 - error / error of the other method; families drawn again."""
        names = sorted(error[key])
        draws = []
        for _ in range(2000):
            pick = rng.choices(names, k=len(names))
            draws.append(
                1
                - sum(sum(error[key][f]) for f in pick) / sum(sum(error[against][f]) for f in pick)
            )
        draws.sort()
        return {
            "less_error": round(1 - whole[key] / whole[against], 4),
            "from": round(draws[50], 4),
            "to": round(draws[1949], 4),
        }

    best = "by difficulty, corrected"
    f1, f2 = cut((best, 20), ("at random", 20)), cut((best, 20), ("at random", 40))
    save("s6_fewer_tasks", {
        "data": "real", "source": "Terminal-Bench 2.0, public leaderboard runs, Apache-2.0", "agents": len(cells), "tasks": len(tasks),
        "families": len({family(a) for a in cells}),
        "mean_error": {str(k): {m: round(whole[m, k], 4) for m in ("at random", "at random, corrected", "by difficulty", best)} for k in SIZES},
        "F1": f1 | {"announced": 0.3, "holds": f1["less_error"] >= 0.3 and f1["from"] > 0}, "F2": f2 | {"holds": f2["less_error"] >= 0},
    })  # fmt: skip


if __name__ == "__main__":
    main()
