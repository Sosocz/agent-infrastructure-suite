"""T57 experiment. GLOP proposes prices. Only integer arithmetic certifies them."""

import json
from time import perf_counter_ns

from ortools.linear_solver import pywraplp

from backend.engines.topology import analytical_bounds
from research.v2.topology_bench import instance

SCALE = 65536


def certify(tasks, deadline, prices):
    agents = {a for row in tasks.values() for a in row["options"]}
    if set(prices) != agents or any(type(p) is not int or p < 0 for p in prices.values()):
        raise ValueError("one nonnegative integer price required per agent")
    minimum = sum(
        min(SCALE * o["cost"] + prices[a] * o["duration"] for a, o in row["options"].items())
        for row in tasks.values()
    )
    return max(0, (minimum - deadline * sum(prices.values()) + SCALE - 1) // SCALE)


def priced(tasks, deadline):
    agents = sorted({a for row in tasks.values() for a in row["options"]})
    base = analytical_bounds(tasks, deadline)
    fallback = dict.fromkeys(agents, base["price_sixteenths"] * (SCALE // 16))
    lp = pywraplp.Solver.CreateSolver("GLOP")
    lp.SetTimeLimit(1000)
    price = {a: lp.NumVar(0, lp.infinity(), "") for a in agents}
    terms = []
    for row in tasks.values():
        term = lp.NumVar(0, lp.infinity(), "")
        for a, opt in row["options"].items():
            lp.Add(term <= opt["cost"] + price[a] * opt["duration"])
        terms.append(term)
    lp.Maximize(sum(terms) - deadline * sum(price.values()))
    choices = [fallback]
    if lp.Solve() == lp.OPTIMAL:
        choices.append({a: max(0, round(p.solution_value() * SCALE)) for a, p in price.items()})
    best = max(choices, key=lambda p: certify(tasks, deadline, p))
    return {
        "pooled": base["cost"],
        "lower": certify(tasks, deadline, best),
        "denominator": SCALE,
        "prices": best,
    }


if __name__ == "__main__":
    report = []
    for n, m, d in [(8, 2, 70), (20, 4, 50), (48, 6, 38), (96, 8, 36), (128, 8, 50)]:
        tasks = instance(n, m)
        start = perf_counter_ns()
        out = priced(tasks, d)
        report.append(
            {"n": n, "agents": m, "deadline": d, "ms": (perf_counter_ns() - start) / 1e6, **out}
        )
    print(json.dumps(report, indent=2))
