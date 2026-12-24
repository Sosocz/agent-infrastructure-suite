"""Only checked answers are stored. Which answers deserve a check, and when must a checked memory be doubted again?

Same agent and stories as bench_upkeep.py. `Contradiction`: a check says the answer was wrong although memories voted for
it. Those memories were right once; they may be out of date. Run with s4/requirements.txt: python bench_revision.py
"""

import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from math import comb
from statistics import mean, stdev

import numpy as np
from bench_equilibrium import CLASSES, world
from common import save

TASKS, START, ROOM, NEAR, EVENT, REPEATS, BUDGETS = 1600, 60, 300, 8, 600, 16, (0.03, 0.1)
SETS = ("banking77", "clinc150", "massive")
STORIES = ("quiet", "wrong memories arrive", "codes change")
POLICIES = {  # which answers to check, what to do with the memories that voted for a wrong answer
    "at random": ("random", "nothing"),
    "weak votes first": ("doubt", "nothing"),
    "unfamiliar messages first": ("novel", "nothing"),
    "at random, forget what misled": ("random", "drop"),
    "weak votes first, forget what misled": ("doubt", "drop"),
    "at random, check again what misled": ("random", "again"),
    "weak votes first, check again what misled": ("doubt", "again"),
    "at random, forget after a bad record": ("random", "record"),
    "at random, keep the last 60": ("random", "window"),
}


def bad(wrong, total, usual):
    """Exact binomial test: this memory votes wrong more often than usual (in the spirit of IB3, Aha and others 1991)."""
    return (
        total
        and sum(
            comb(total, k) * usual**k * (1 - usual) ** (total - k) for k in range(wrong, total + 1)
        )
        <= 0.05
    )


def play(near, sim, codes, order, luck, budget, choice, revise, story, after, planted):
    n, stored, inside, right, record = len(codes), {}, np.zeros(len(codes), bool), [], {}
    truth = lambda i, t: (
        after.get(codes[i], codes[i]) if story == "codes change" and t >= EVENT else codes[i]
    )

    def keep(i, code):
        stored.pop(i, None)
        stored[i], inside[i], record[i] = code, True, [0, 0]
        if len(stored) > (60 if revise == "window" else ROOM):
            drop(next(iter(stored)))

    def drop(i):
        del stored[i]
        inside[i] = False

    for i in order[:START]:
        keep(i, codes[i])
    purse, spent, level, queue, tried = 0.0, 0, 0.5, [], [1, 4]
    for t in range(TASKS):
        if story == "wrong memories arrive" and t == EVENT:
            for i, code in planted.items():
                keep(i, code)
        i = order[(START + t) % n]
        if inside[i]:
            drop(i)
        kept = near[i][inside[near[i]]][:NEAR].tolist()
        votes = Counter(stored[j] for j in kept)
        top = max(votes.values())
        said = next(stored[j] for j in kept if votes[stored[j]] == top)
        right.append(said == truth(i, t))
        purse += budget
        while queue and purse >= 1:  # doubted memories come first
            j = queue.pop(0)
            if j in stored:
                purse, spent = purse - 1, spent + 1
                stored[j] = truth(j, t)
        signal = top / len(kept) if choice == "doubt" else float(sim[i][kept[0]])
        if choice == "random":
            wanted = luck[t] < budget and (purse > 0 or revise != "again")
        else:  # the threshold follows the budget
            wanted = purse >= 1 and signal <= level
            level = level - 0.02 if wanted else min(1.0, level + 0.02 * budget)
        if not wanted:
            continue
        purse, spent = purse - 1, spent + 1
        good = truth(i, t)
        misled = [j for j in kept if stored[j] == said] if said != good else []
        tried = [0.98 * tried[0] + (said != good), 0.98 * tried[1] + 1]
        for j in kept:
            record[j][0] += stored[j] != good
            record[j][1] += 1
        keep(i, good)
        if revise == "drop":
            for j in misled:
                if j in stored and len(stored) > NEAR:
                    drop(j)
        elif revise == "again":
            queue += [j for j in misled if j not in queue]
        elif revise == "record":
            for j in kept:
                if (
                    j in stored
                    and len(stored) > NEAR
                    and bad(*record[j], min(0.9, tried[0] / tried[1]))
                ):
                    drop(j)
    return mean(right[:EVENT]), mean(right[EVENT:]), spent


def one(job):
    name, story, seed = job
    codes, sim, rng = world(name, f"upkeep{seed}")
    np.fill_diagonal(sim, -1)
    near, n = np.argsort(-sim, axis=1, kind="stable"), len(codes)
    order = rng.sample(range(n), n)
    luck = [rng.random() for _ in range(TASKS)]
    a, b = rng.sample(range(CLASSES), 2)
    moved = rng.sample(range(CLASSES), 6)
    after = dict(zip(moved, moved[1:] + moved[:1]))
    planted = {
        i: (b if codes[i] == a else a)
        for c in (a, b)
        for i in [i for i in order if codes[i] == c][:20]
    }
    return name, story, {
        f"{x} {p}": play(near, sim, codes, order, luck, x, *how, story, after, planted) for x in BUDGETS for p, how in POLICIES.items()
    }  # fmt: skip


def main():
    repeats = int(sys.argv[1]) if len(sys.argv) > 1 else REPEATS
    jobs = [(n, s, r) for n in SETS for s in STORIES for r in range(repeats)]
    with ProcessPoolExecutor(5) as pool:
        got = list(pool.map(one, jobs))
    sets = {}
    for name in SETS:
        for story in STORIES:
            mine, table = [o for n, s, o in got if (n, s) == (name, story)], {}
            for p in POLICIES:
                table[p] = {}
                for b in BUDGETS:
                    v, base = [o[f"{b} {p}"] for o in mine], [o[f"{b} at random"] for o in mine]
                    gap = [x[1] - y[1] for x, y in zip(v, base)]
                    table[p][f"{b:.0%}"] = {"before": round(mean(x[0] for x in v), 4), "after": round(mean(x[1] for x in v), 4), "checks": round(mean(x[2] for x in v), 1),
                                            "gain_over_random": round(mean(gap), 4), "error": round(stdev(gap) / len(gap) ** 0.5, 4), "draws": [round(x[1], 4) for x in v]}  # fmt: skip
            sets[f"{name}, {story}"] = table
    save("s4_revision", {"data": "real", "source": "Banking77 (CC-BY-4.0), CLINC150 (CC-BY-3.0) and MASSIVE (CC-BY-4.0), codes replaced", "agent": "vote of the 8 nearest messages, no language model",
                         "tasks": TASKS, "event_at": EVENT, "repeats": repeats, "sets": sets})  # fmt: skip


if __name__ == "__main__":
    main()
