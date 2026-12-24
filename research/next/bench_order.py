"""J of s6/PROTOCOLE.md: in which order should tasks be run to know, for certain, if an agent reaches a threshold?

Rule of Ben-Dov (1981) for k-out-of-n systems with equal costs: run the task ranked k-th by chance of success,
k being the number of successes still needed. Public runs of Terminal-Bench 2.0, no model called.
"""

import random
from collections import defaultdict
from itertools import product
from statistics import mean, median

from bench_portfolio import family, table
from common import save

SEED, REPEATS = 6062026, 200


def run(truth, need, pick):
    """Tasks run until the verdict is certain. `pick(left, needed)` chooses the next one."""
    left, spent = list(truth), 0
    while 0 < need <= len(left):
        t = pick(left, need)
        left.remove(t)
        need -= truth[t]
        spent += 1
    return spent, need <= 0


def exact(p, need):
    """Least expected number of tasks over every adaptive order, by dynamic programming. For small lists only."""
    from functools import cache

    @cache
    def cost(left, k):
        if k <= 0 or k > len(left):
            return 0.0
        rest = [left[:i] + left[i + 1 :] for i in range(len(left))]
        return 1 + min(
            p[t] * cost(r, k - 1) + (1 - p[t]) * cost(r, k) for t, r in zip(left, rest, strict=True)
        )

    return cost(tuple(range(len(p))), need)


def expected(p, need, pick):
    total = 0.0
    for world in product((0, 1), repeat=len(p)):
        chance = 1.0
        for x, q in zip(world, p, strict=True):
            chance *= q if x else 1 - q
        total += chance * run(dict(enumerate(world)), need, pick)[0]
    return total


def main():
    cells, tasks = table()
    rng = random.Random(SEED)
    level = {a: {t: mean(y for y, _ in by[t]) for t in tasks} for a, by in cells.items()}
    need = round(len(tasks) * median(mean(level[a].values()) for a in cells))
    spent = defaultdict(lambda: defaultdict(list))
    wrong = 0
    for a, by in cells.items():
        others = [b for b in cells if family(b) != family(a)]
        known = {t: mean(level[b][t] for b in others) for t in tasks}
        orders = {
            "at random": lambda left, k: rng.choice(left),
            "easiest first": lambda left, k, known=known: max(left, key=known.get),
            "hardest first": lambda left, k, known=known: min(left, key=known.get),
            "k-th easiest": lambda left, k, known=known: sorted(left, key=known.get)[-k],
        }
        for _ in range(REPEATS):
            truth = {t: rng.choice(by[t])[0] for t in tasks}
            for name, pick in orders.items():
                n, reached = run(truth, need, pick)
                wrong += reached != (sum(truth.values()) >= need)
                spent[name][family(a)].append(n)
    whole = {m: mean(x for v in by.values() for x in v) for m, by in spent.items()}
    names, draws = sorted(spent["at random"]), []
    for _ in range(2000):
        pick = rng.choices(names, k=len(names))
        draws.append(1 - sum(sum(spent["k-th easiest"][f]) for f in pick) / sum(sum(spent["at random"][f]) for f in pick))  # fmt: skip
    draws.sort()
    saved = 1 - whole["k-th easiest"] / whole["at random"]
    gaps = []
    for _ in range(
        40
    ):  # the rule against every possible order, on lists small enough to try them all
        p = [rng.random() for _ in range(7)]
        k = rng.randint(1, 7)
        gaps.append(expected(p, k, lambda left, n, p=p: sorted(left, key=p.__getitem__)[-n]) - exact(p, k))  # fmt: skip
    save("s6_order", {
        "data": "real", "source": "Terminal-Bench 2.0, public leaderboard runs, Apache-2.0", "agents": len(cells), "tasks": len(tasks), "needed": need,
        "orders": {m: {"tasks_run": round(v, 1), "share": round(v / len(tasks), 4)} for m, v in whole.items()},
        "J1": {"announced": 0.15, "less_tasks": round(saved, 4), "from": round(draws[50], 4), "to": round(draws[1949], 4), "holds": saved >= 0.15 and draws[50] > 0},
        "J2": {"wrong_verdicts": wrong, "runs": len(cells) * REPEATS * 4, "holds": wrong == 0},
        "rule_against_every_order": {"lists": len(gaps), "worst_gap": round(max(gaps), 9)},
    })  # fmt: skip


if __name__ == "__main__":
    main()
