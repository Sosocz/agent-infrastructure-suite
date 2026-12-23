"""Fixed synthetic instance family. Compare witnesses under identical budgets."""

import json
from functools import partial
from graphlib import TopologicalSorter
from random import Random
from time import perf_counter_ns

import ortools

from backend.engines.topology import solve


def instance(n, agents):
    rng = Random(3900 + n)
    tasks = {}
    for i in range(n):
        parents = [k for k in tasks if rng.random() < 2 / n]
        options = {
            str(a): {"duration": rng.randint(1, 12), "cost": rng.randint(1, 30)}
            for a in range(agents)
        }
        tasks[str(i)] = {"parents": parents, "options": options}
    return tasks


def greedy(tasks, deadline, budget):
    ready, ends = {}, {}
    cost = 0
    for name in TopologicalSorter({k: v["parents"] for k, v in tasks.items()}).static_order():
        row = tasks[name]
        t = max((ends[p] for p in row["parents"]), default=0)
        end, fee, a = min(
            (max(t, ready.get(a, 0)) + opt["duration"], opt["cost"], a)
            for a, opt in row["options"].items()
        )
        ready[a] = ends[name] = end
        cost += fee
    return {
        "total_cost": cost,
        "makespan": max(ends.values()),
        "feasible": cost <= budget and max(ends.values()) <= deadline,
    }


def single(tasks, deadline, budget):
    choices = []
    for agent in tasks["0"]["options"]:
        cost = sum(v["options"][agent]["cost"] for v in tasks.values())
        finish = sum(v["options"][agent]["duration"] for v in tasks.values())
        if cost <= budget and finish <= deadline:
            choices.append((cost, finish))
    return min(choices, default=None)


def main():
    report = {"ortools": ortools.__version__, "cases": []}
    for size, agents, deadline in [(8, 2, 70), (20, 4, 50), (48, 6, 38), (96, 8, 36)]:
        tasks = instance(size, agents)
        budget = size * 24
        case = {"n": size, "agents": agents, "deadline": deadline, "budget": budget}
        for name, method in [
            ("best_single_cost_finish", single),
            ("earliest_finish", greedy),
            ("cp_sat", partial(solve, use_hint=False)),
            ("hinted", solve),
        ]:
            times = []
            outcomes = []
            for _ in range(3):
                start = perf_counter_ns()
                result = method(tasks, deadline, budget)
                times.append(perf_counter_ns() - start)
                if name in {"cp_sat", "hinted"}:
                    result.pop("schedule")
                outcomes.append(result)
            case[name] = {"times_ns": times, "results": outcomes}
        report["cases"].append(case)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
