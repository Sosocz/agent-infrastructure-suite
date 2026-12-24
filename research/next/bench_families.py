"""After a real failure of Claude, GPT or Gemini, who should try next? Public runs of Terminal-Bench 2.0. No model is called.

Superseded by bench_second_chance.py: a failure counted here once per rival.

Same measure as P2 in bench_portfolio.py, one direction at a time. Exploratory: nine cells, no hypothesis fixed before.
Agents compared have the same mean success, 5 points apart at most. Intervals: tasks drawn again.
"""

import random
from collections import defaultdict
from statistics import mean

from bench_portfolio import family, interval, table
from common import save

NAMES = {"Anthropic": "Claude", "OpenAI": "GPT", "Google": "Gemini"}


def main():
    got = table()
    cells = got[0] if isinstance(got, tuple) else got
    cells = {a: by for a, by in cells.items() if family(a) in NAMES and "oss" not in a}
    tasks = sorted(set.intersection(*(set(by) for by in cells.values())))
    level = {a: mean(mean(y for y, _ in by[t]) for t in tasks) for a, by in cells.items()}
    rng, out = random.Random(4042026), {}
    weigh = lambda rows: sum(n * p for n, p in rows) / sum(n for n, _ in rows)
    for first, one in NAMES.items():
        for second, two in NAMES.items():
            again, other = defaultdict(list), defaultdict(list)
            for a, by in cells.items():
                if family(a) != first:
                    continue
                rivals = [
                    b
                    for b in cells
                    if b != a and family(b) == second and abs(level[a] - level[b]) < 0.05
                ]
                for t in tasks:
                    y = [y for y, _ in by[t]]
                    if (lost := y.count(0)) and len(y) > 1 and rivals:
                        again[t].append((lost, sum(y) / (len(y) - 1)))
                        other[t] += [(lost, mean(v for v, _ in cells[b][t])) for b in rivals]
            shared = sorted(other)
            load = {t: sum(n for n, _ in again[t]) for t in shared}
            total = sum(load.values())
            gap = interval(
                {
                    t: (weigh(other[t]) - weigh(again[t])) * load[t] * len(shared) / total
                    for t in shared
                },
                rng,
            )
            out[f"{one} fails, then {'another ' if first == second else ''}{two} agent"] = {
                "same_agent_again": round(sum(weigh(again[t]) * load[t] for t in shared) / total, 4),
                "this_one": round(sum(weigh(other[t]) * load[t] for t in shared) / total, 4), **{k: gap[k] for k in ("gap", "from", "to")},
            }  # fmt: skip
    save("s4_families", {"data": "real", "source": "Terminal-Bench 2.0, public leaderboard runs, Apache-2.0", "agents": len(cells), "tasks": len(tasks), "after_a_failure": out})  # fmt: skip


if __name__ == "__main__":
    main()
