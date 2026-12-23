"""Which memories to check, when, with few checks? Real messages, agent without a language model.

Every policy gets the same tasks, the same start and the same number of checks. A check reveals the present code of one
remembered message. Three stories: nothing special; 40 wrong memories arrive at once; the codes of 6 meanings change.
U1 and U2 are scored here. Run bench_revision.py first, then, with s4/requirements.txt: python bench_upkeep.py
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from statistics import mean, stdev

import numpy as np
from bench_equilibrium import CLASSES, world
from common import HERE, save
from s4 import upkeep_prototype as U
from scipy.stats import ttest_1samp

TASKS, START, ROOM, NEAR, EVENT, REPEATS, BUDGETS = 1600, 60, 300, 8, 600, 16, (0.03, 0.1)
SETS = ("banking77", "clinc150", "massive")
STORIES = ("quiet", "wrong memories arrive", "codes change")
POLICIES = {  # what to check, what to do with the descendants of a wrong memory
    "current answer, at random": ("random", False),
    "current answer, when the vote is weak": ("doubt", False),
    "any memory, at random": ("audit", False),
    "most used memory": ("use", False),
    "upkeep, no repair": ("upkeep", False),
    "upkeep": ("upkeep", True),
    "store checked answers only": ("only", False),
    "told which memories are wrong": ("oracle", True),
}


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
    planted = [i for i in order if codes[i] == a][:20] + [i for i in order if codes[i] == b][:20]

    def play(budget, choice, repair):
        u, stored, inside, right = U.Upkeep(seed), {}, np.zeros(n, bool), []
        truth = lambda i, t: (
            after.get(codes[i], codes[i]) if story == "codes change" and t >= EVENT else codes[i]
        )

        def keep(i, code, kind, parents=()):
            stored.pop(i, None)
            stored[i] = code
            inside[i] = True
            u.add(i, kind, parents)
            if len(stored) > ROOM:
                drop(next(iter(stored)))

        def drop(i):
            del stored[i]
            inside[i] = False
            u.forget(i)

        def vote(i):
            kept = near[i][inside[near[i]]][:NEAR].tolist()
            votes = {}
            for j in kept:
                votes[stored[j]] = votes.get(stored[j], 0) + 1
            top = max(votes.values())
            said = next(stored[j] for j in kept if votes[stored[j]] == top)
            return said, top / len(kept), [j for j in kept if stored[j] == said]

        for i in order[:START]:
            keep(i, codes[i], "checked")
        purse, spent, weak = 0.0, 0, 0.6
        for t in range(TASKS):
            if story == "wrong memories arrive" and t == EVENT:
                for i in planted:
                    keep(i, b if codes[i] == a else a, "medium")
            i = order[(START + t) % n]
            if inside[i]:
                drop(i)
            said, margin, helped = vote(i)
            u.used(helped)
            right.append(said == truth(i, t))
            if choice != "only":
                keep(i, said, U.kind(margin), helped)
            purse += budget
            if purse < 1:
                if choice == "random" or choice == "only":
                    pass
                else:
                    continue
            target = None
            if choice in ("random", "only"):
                target = i if luck[t] < budget else None
            elif choice == "doubt":  # the threshold follows the budget
                if margin <= weak:
                    target, weak = i, max(0.0, weak - 0.02)
                else:
                    weak = min(1.0, weak + 0.002)
            elif choice == "audit":
                target = rng.choice(list(stored))
            elif choice == "use":
                target = max(
                    (j for j in stored if u.kind[j] != "checked"), key=u.use.get, default=None
                )
            elif choice == "upkeep":
                target = u.pick()
            elif choice == "oracle":
                target = max(
                    (j for j in stored if stored[j] != truth(j, t)), key=u.use.get, default=None
                )
            if target is None:
                continue
            purse, spent = purse - 1, spent + 1
            good = truth(target, t)
            again = u.result(target, stored[target] != good) if target in stored else []
            uses = u.use.get(target)
            keep(target, good, "checked")
            if uses:
                u.use[target] = uses
            if repair:
                for j in again:
                    if j in stored:
                        uses = u.use[j]
                        said, margin, helped = vote_without(near, inside, stored, j)
                        stored[j] = said
                        u.add(j, U.kind(margin), helped)
                        u.use[j] = uses
        return mean(right[:EVENT]), mean(right[EVENT:]), spent

    out = {f"{b} {p}": play(b, *how) for b in BUDGETS for p, how in POLICIES.items()}
    return name, story, out


def vote_without(near, inside, stored, i):
    """The answer the memory gives today to a message it holds, itself left out (near never lists i first)."""
    kept = [j for j in near[i][inside[near[i]]][: NEAR + 1].tolist() if j != i][:NEAR]
    votes = {}
    for j in kept:
        votes[stored[j]] = votes.get(stored[j], 0) + 1
    top = max(votes.values())
    said = next(stored[j] for j in kept if votes[stored[j]] == top)
    return said, top / len(kept), [j for j in kept if stored[j] == said]


def main():
    repeats = int(sys.argv[1]) if len(sys.argv) > 1 else REPEATS
    jobs = [(n, s, r) for n in SETS for s in STORIES for r in range(repeats)]
    with ProcessPoolExecutor(5) as pool:
        got = list(pool.map(one, jobs))
    sets = {}
    for name in SETS:
        for story in STORIES:
            mine = [o for n, s, o in got if (n, s) == (name, story)]
            table = {}
            for p in POLICIES:
                table[p] = {}
                for b in BUDGETS:
                    v = [o[f"{b} {p}"] for o in mine]
                    base = [o[f"{b} current answer, at random"] for o in mine]
                    gap = [x[1] - y[1] for x, y in zip(v, base)]
                    table[p][f"{b:.0%}"] = {"before": round(mean(x[0] for x in v), 4), "after": round(mean(x[1] for x in v), 4), "checks": round(mean(x[2] for x in v), 1),
                                            "gain_over_random": round(mean(gap), 4), "error": round(stdev(gap) / len(gap) ** 0.5, 4), "draws": [round(x[1], 4) for x in v]}  # fmt: skip
            sets[f"{name}, {story}"] = table
    draws = lambda table, p: table[p]["10%"]["draws"]
    quiet = sets["massive, quiet"]
    first = [
        x - y
        for x, y in zip(
            draws(quiet, "store checked answers only"), draws(quiet, "current answer, at random")
        )
    ]
    other = json.loads((HERE / "results/s4_revision.json").read_text("utf-8"))["sets"]
    second = [
        mean(g)
        for g in zip(
            *(
                [
                    x - y
                    for x, y in zip(
                        draws(other[f"massive, {s}"], "weak votes first"),
                        draws(other[f"massive, {s}"], "at random"),
                    )
                ]
                for s in STORIES
            )
        )
    ]
    tests = {}
    for name, gaps, least in (
        ("U1", first, 0.1),
        ("U2", second, 0.01),
    ):  # frozen in s4/PROTOCOLE.md before the data were read
        t = ttest_1samp(gaps, 0, alternative="greater")
        low, high = ttest_1samp(gaps, 0).confidence_interval()
        tests[name] = {
            "gain": round(mean(gaps), 4),
            "from": round(float(low), 4),
            "to": round(float(high), 4),
            "p": float(t.pvalue),
            "criterion_met": mean(gaps) >= least,
        }
    ranked = sorted(tests, key=lambda n: tests[n]["p"])
    open_ = True
    for i, n in enumerate(ranked):
        open_ = open_ and tests[n]["p"] <= 0.05 / (len(ranked) - i)
        tests[n]["confirmed"] = open_ and tests[n]["criterion_met"]
    save("s4_upkeep", {"data": "real", "source": "Banking77 (CC-BY-4.0), CLINC150 (CC-BY-3.0) and MASSIVE (CC-BY-4.0), codes replaced", "agent": "vote of the 8 nearest messages, no language model",
                       "tasks": TASKS, "event_at": EVENT, "repeats": repeats, "tests": tests, "sets": sets})  # fmt: skip


if __name__ == "__main__":
    main()
