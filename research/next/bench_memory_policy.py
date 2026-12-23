"""What should an agent store when only a share of its answers is ever checked? Real messages, no language model.

Same agent as bench_equilibrium.py (vote of the 8 nearest messages), starting from 40 verified entries. Exploratory.
Run with s4/requirements.txt: python bench_memory_policy.py
"""

from concurrent.futures import ProcessPoolExecutor
from statistics import mean, stdev

import numpy as np
from bench_equilibrium import CLASSES, NEAR, world
from common import save

TASKS, START, ROOM, REPEATS, SHARES = 1500, 40, 300, 12, (0.02, 0.05, 0.1, 0.2, 0.4)
POLICIES = (
    "store every answer",
    "store checked answers only",
    "store unanimous answers too",
    "copies weigh less at each step",
    "copies serve only without a checked one",
    "store every answer, evict copies first",
)


def vote(memory, near, policy):
    """memory: {text: (code, copies since a checked answer)}. Returns code, unanimous, depth of the answer."""
    kept = near[np.isin(near, list(memory))][:NEAR]
    if policy == POLICIES[4] and any(memory[i][1] == 0 for i in kept):
        kept = [i for i in kept if memory[i][1] == 0]
    votes = {}
    for i in kept:
        code, depth = memory[i]
        votes[code] = votes.get(code, 0) + (0.5**depth if policy == POLICIES[3] else 1)
    top = max(votes.values())
    said = next(memory[i][0] for i in kept if votes[memory[i][0]] == top)
    return said, len(votes) == 1, 1 + min(memory[i][1] for i in kept if memory[i][0] == said)


def one(job):
    name, seed = job
    codes, sim, rng = world(name, f"policy{seed}")
    np.fill_diagonal(sim, -1)
    near, out = np.argsort(-sim, axis=1, kind="stable"), {}
    order = rng.sample(range(len(codes)), len(codes))
    luck = [rng.random() for _ in range(TASKS)]  # the same checks for every policy
    for v in SHARES:
        for policy in POLICIES:
            memory, right = {i: (codes[i], 0) for i in order[:START]}, []
            for t in range(TASKS):
                i = order[(START + t) % len(order)]
                memory.pop(i, None)
                said, unanimous, depth = vote(memory, near[i], policy)
                right.append(said == codes[i])
                if luck[t] < v:
                    memory[i] = (codes[i], 0)
                elif policy != POLICIES[1] and (policy != POLICIES[2] or unanimous):
                    memory[i] = (said, depth)
                if len(memory) > ROOM:
                    copies = [k for k, (_, d) in memory.items() if d]
                    oldest = policy == POLICIES[0] or not copies
                    memory.pop(next(iter(memory)) if oldest else copies[0])
            out[f"{v} {policy}"] = mean(right[-500:])
    return name, out


def main():
    jobs, sets = [(n, s) for n in ("banking77", "clinc150") for s in range(REPEATS)], {}
    with ProcessPoolExecutor(5) as pool:
        got = list(pool.map(one, jobs))
    for name in ("banking77", "clinc150"):
        mine = [o for n, o in got if n == name]
        table = {}
        for p in POLICIES:
            table[p] = {f"{v:.0%}": round(mean(o[f"{v} {p}"] for o in mine), 4) for v in SHARES}
        gaps = {}
        for v in SHARES:
            g = [o[f"{v} {POLICIES[1]}"] - o[f"{v} {POLICIES[0]}"] for o in mine]
            gaps[f"{v:.0%}"] = {
                "gap": round(mean(g), 4),
                "error": round(stdev(g) / len(g) ** 0.5, 4),
            }
        sets[name] = {
            "checked_share_shown": 0.05,
            "success": table,
            "checked_only_minus_everything": gaps,
        }
    save("s4_memory_policy", {"data": "real", "source": "Banking77 (CC-BY-4.0) and CLINC150 (CC-BY-3.0), codes replaced", "classes": CLASSES, "room": ROOM,
                              "tasks": TASKS, "repeats": REPEATS, "sets": sets})  # fmt: skip


if __name__ == "__main__":
    main()
