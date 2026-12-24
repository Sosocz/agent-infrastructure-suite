"""P1 and P2 of s4/PROTOCOLE.md, on public runs of real agents (Terminal-Bench 2.0). No model is called.

The P2 of this file is wrong, kept as it was published: see bench_second_chance.py.

A plan is learned on half of the tasks. On the others, attempts are real trials drawn without replacement.
"""

import json
import random
from collections import defaultdict
from statistics import mean, median

from common import HERE, engine, save

SEED, SPLITS, LAST = 4042026, 200, 4
P = engine("portfolio")
FAMILIES = {"claude": "Anthropic", "gpt": "OpenAI", "gemini": "Google", "grok": "xAI", "qwen": "Alibaba", "kimi": "Moonshot",
            "glm": "Zhipu", "minimax": "MiniMax", "deepseek": "DeepSeek"}  # fmt: skip


def family(name):
    return next(v for k, v in FAMILIES.items() if k in name.split(" | ")[1].lower())


def table():
    """Agents whose cost is known for more than 90 % of the runs, missing costs replaced by the median of the agent."""
    out = {}
    for agent, by in json.loads((HERE / "data/terminal-bench.json").read_text("utf-8"))[
        "runs"
    ].items():
        known = [c for v in by.values() for _, c in v if c]
        if len(known) > 0.9 * sum(len(v) for v in by.values()):
            m = median(known)
            out[agent] = {t: [(y, c or m) for y, c in v] for t, v in by.items()}
    tasks = sorted(set.intersection(*(set(v) for v in out.values())))
    return out, tasks


def replay(cells, order, task, rng):
    """One real sequence: solved, attempts, cost. A trial is never used twice; when none is left, one is drawn again."""
    decks, cost = {}, 0.0
    for n, a in enumerate(order, 1):
        deck = decks.get(a) or rng.sample(cells[a][task], len(cells[a][task]))
        y, c = deck.pop()
        decks[a] = deck
        cost += c
        if y:
            return 1, n, cost
    return 0, len(order), cost


def interval(per_task, rng, draws=2000):
    v = list(per_task.values())
    got = sorted(mean(rng.choices(v, k=len(v))) for _ in range(draws))
    return {"gap": round(mean(v), 4), "from": round(got[draws // 40], 4), "to": round(got[-draws // 40], 4),
            "p": round((sum(g <= 0 for g in got) + 1) / (draws + 1), 5)}  # fmt: skip


def main():
    cells, tasks = table()
    rng = random.Random(SEED)
    solved = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )  # policy -> attempts -> task -> outcomes
    paid = defaultdict(lambda: defaultdict(list))
    mixed = []
    for _ in range(SPLITS):
        learn = set(rng.sample(tasks, len(tasks) // 2))
        rows = [
            {"agent": a, "task": t, "y": y, "cost": c}
            for a, by in cells.items()
            for t in learn
            for y, c in by[t]
        ]
        rate, cost = P.rates(rows)
        one = dict.fromkeys(cost, 1.0)
        best = max(sorted(rate), key=lambda a: mean(rate[a].values()))
        cheap = max(sorted(rate), key=lambda a: mean(rate[a].values()) / cost[a])
        second = max(
            (a for a in sorted(rate) if family(a) != family(best)),
            key=lambda a: mean(rate[a].values()),
        )
        free = P.plan(rate, one, LAST)[0]
        orders = {
            "retry the best agent": [best] * LAST,
            "best agents in order of success": sorted(rate, key=lambda a: -mean(rate[a].values()))[
                :LAST
            ],
            "best, then best of another family": [best, second] * 2,
            "greedy on what is left, cost ignored": free,
            "retry the best value for money": [cheap] * LAST,
            "greedy on what is left, per unit of cost": P.plan(rate, cost, LAST)[0],
        }
        mixed.append(len({family(a) for a in free[:3]}))
        for name, order in orders.items():
            for t in tasks:
                if t in learn:
                    continue
                y, n, _ = replay(cells, order, t, rng)
                for k in range(1, LAST + 1):
                    solved[name][k][t].append(int(y and n <= k))
                y3, _, c3 = replay(cells, order[:3], t, rng)
                paid[name][t].append((y3, c3))
    curve = {
        n: {str(k): round(mean(mean(v) for v in by.values()), 4) for k, by in d.items()}
        for n, d in solved.items()
    }
    gap = {
        t: mean(v) - mean(solved["retry the best agent"][3][t])
        for t, v in solved["greedy on what is left, cost ignored"][3].items()
    }
    p1 = interval(gap, rng)

    # P2: after one real failure, same agent again or an agent of another family with the same mean success
    level = {a: mean(mean(y for y, _ in by[t]) for t in tasks) for a, by in cells.items()}
    again, other, sibling = defaultdict(list), defaultdict(list), defaultdict(list)
    for a, by in cells.items():
        near = [b for b in cells if b != a and abs(level[a] - level[b]) < 0.05]
        for t in tasks:
            y = [y for y, _ in by[t]]
            lost = y.count(0)
            if not lost or len(y) < 2:
                continue
            again[t].append(
                (lost, sum(y) / (len(y) - 1))
            )  # P(second trial succeeds | first failed), without replacement
            for b in near:
                (other if family(b) != family(a) else sibling)[t].append(
                    (lost, mean(v for v, _ in cells[b][t]))
                )
    w = lambda rows: sum(n * p for n, p in rows) / sum(n for n, _ in rows)
    shared = sorted(set(again) & set(other))
    load = {t: sum(n for n, _ in again[t]) for t in shared}
    total = sum(load.values())
    diff = {t: (w(other[t]) - w(again[t])) * load[t] * len(shared) / total for t in shared}
    p2 = interval(diff, rng)
    save("s4_portfolio", {
        "data": "real", "source": "Terminal-Bench 2.0, public leaderboard runs, Apache-2.0", "agents": len(cells), "tasks": len(tasks),
        "runs": sum(len(v) for by in cells.values() for v in by.values()), "families": len({family(a) for a in cells}), "splits": SPLITS,
        "solved_by_attempts": curve,
        "three_attempts": {n: {"solved": round(mean(mean(y for y, _ in v) for v in d.values()), 4),
                               "cost_per_solved_task_cents": round(sum(c for v in d.values() for _, c in v) / sum(y for v in d.values() for y, _ in v), 2)}
                           for n, d in paid.items()},
        "P1": p1 | {"holds": p1["gap"] >= 0.03 and p1["from"] > 0},
        "P2": p2 | {"same_agent_again": round(sum(w(again[t]) * load[t] for t in shared) / total, 4),
                    "another_family": round(sum(w(other[t]) * load[t] for t in shared) / total, 4),
                    "same_family_other_agent": round(sum(w(sibling[t]) * load[t] for t in shared if t in sibling) / sum(load[t] for t in shared if t in sibling), 4),
                    "holds": p2["gap"] >= 0.05 and p2["from"] > 0},
        "families_in_the_first_three": round(mean(mixed), 2),
    })  # fmt: skip


if __name__ == "__main__":
    main()
