"""P2 of s4/PROTOCOLE.md computed again, after Codex3 found a flaw in the first count. No model is called.

First count (bench_portfolio.py): "the same agent again" also held agents that had no comparable rival, and a failure
counted once per rival. Here one line is one agent on one task: both sides are read on the same failures, and a failure
counts once, however many rivals there are. Intervals: tasks drawn again, numerator and denominator together.
"""

import random
from collections import defaultdict
from statistics import mean

from bench_portfolio import SEED, family, table
from common import save

DRAWS, NEAR = 2000, 0.05
NAMES = {"Anthropic": "Claude", "OpenAI": "GPT", "Google": "Gemini"}


def lines(cells, tasks, rival, near=NEAR):
    """(task, failures, P(second trial of the same agent), P(one trial of a rival)), rivals weighing the same."""
    level = {a: mean(mean(y for y, _ in by[t]) for t in tasks) for a, by in cells.items()}
    out = []
    for a, by in cells.items():
        rivals = [b for b in cells if b != a and rival(a, b) and abs(level[a] - level[b]) < near]
        for t in tasks if rivals else []:
            y = [v for v, _ in by[t]]
            if (lost := y.count(0)) and len(y) > 1:
                out.append((t, lost, sum(y) / (len(y) - 1), mean(mean(v for v, _ in cells[b][t]) for b in rivals)))  # fmt: skip
    return out


def measure(rows, tasks, rng):
    n, gain, again = defaultdict(float), defaultdict(float), 0.0
    for t, lost, same, other in rows:
        n[t] += lost
        gain[t] += lost * (other - same)
        again += lost * same
    total = sum(n.values())
    got = []
    for _ in range(DRAWS):
        drawn = rng.choices(tasks, k=len(tasks))
        got.append(sum(gain[t] for t in drawn) / (sum(n[t] for t in drawn) or 1))
    got.sort()
    gap = sum(gain.values()) / total
    return {"failures": int(total), "same_agent_again": round(again / total, 4), "this_one": round(again / total + gap, 4),
            "gap": round(gap, 4), "from": round(got[DRAWS // 40], 4), "to": round(got[-DRAWS // 40], 4)}  # fmt: skip


def main():
    cells, tasks = table()
    rng = random.Random(SEED)
    apart = lambda a, b: family(a) != family(b)
    main_ = measure(lines(cells, tasks, apart), tasks, rng)
    out = {
        "data": "real", "source": "Terminal-Bench 2.0, public leaderboard runs, Apache-2.0", "agents": len(cells), "tasks": len(tasks),
        "found_by": "Codex3, independent review", "P2": main_ | {"holds": main_["gap"] >= 0.05 and main_["from"] > 0},
        "same_family_other_agent": measure(lines(cells, tasks, lambda a, b: not apart(a, b)), tasks, rng),
        "other_ways_to_match_the_agents": {str(d): measure(lines(cells, tasks, apart, d), tasks, rng) for d in (0.02, 0.03, 0.1)},
    }  # fmt: skip
    three = {a: by for a, by in cells.items() if family(a) in NAMES and "oss" not in a}
    shared = sorted(set.intersection(*(set(by) for by in three.values())))
    out["after_a_failure"] = {
        f"{one} fails, then {'another ' if first == second else ''}{two} agent": measure(
            lines(three, shared, lambda a, b, f=first, s=second: (family(a), family(b)) == (f, s)), shared, rng)
        for first, one in NAMES.items() for second, two in NAMES.items()
    }  # fmt: skip
    save("s4_second_chance", out)


if __name__ == "__main__":
    main()
