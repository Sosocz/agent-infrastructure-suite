"""T39/T44 cross-checks. Run as a module with OR-Tools 9.14.6206."""

import json
from itertools import product
from pathlib import Path
from random import Random

from backend.engines import independence, topology


def slots(tasks, deadline, budget):
    # Enumerate concrete placements, including idle time. No topological ordering heuristic.
    choices = {}
    for task, spec in tasks.items():
        choices[task] = [
            (agent, t, t + opt["duration"], opt["cost"])
            for agent, opt in spec["options"].items()
            for t in range(deadline - opt["duration"] + 1)
        ]
    best = None
    for candidate in product(*choices.values()):
        plan = dict(zip(choices, candidate, strict=True))
        if any(plan[p][2] > plan[t][1] for t in tasks for p in tasks[t]["parents"]):
            continue
        occupied = [(a, i) for a, s, e, _ in candidate for i in range(s, e)]
        if len(set(occupied)) != len(occupied):
            continue
        score = (sum(c for *_, c in candidate), max(e for _, _, e, _ in candidate))
        if score[0] <= budget and (best is None or score < best):
            best = score
    return best


def check_schedule(rng):
    for _ in range(120):
        tasks = {}
        for i in range(rng.randint(1, 4)):
            tasks[str(i)] = {
                "parents": [p for p in tasks if rng.random() < 0.3],
                "options": {
                    a: {"duration": rng.randint(1, 4), "cost": rng.randint(0, 5)} for a in "xy"
                },
            }
        deadline = rng.randint(1, 5)
        budget = rng.randint(0, 15)
        exact = slots(tasks, deadline, budget)
        result = topology.solve(tasks, deadline, budget)
        if exact is None:
            assert result["status"] == "infeasible"
        else:
            assert result["status"] == "optimal" and result["relative_gap"] == 0
            assert (result["total_cost"], result["makespan"]) == exact


def check_sets(rng):
    loose = 0
    for _ in range(600):
        masks = [rng.randrange(1, 256) for _ in range(rng.randint(1, 35))]
        # DP over the 128 possible subsets of the seven live factors.
        dp = {0: 0}
        for mask in masks:
            if mask & 128:
                continue
            for used, n in list(dp.items()):
                if used & mask == 0:
                    dp[used | mask] = max(dp.get(used | mask, 0), n + 1)
        origins = {str(i): str(i) for i in range(8)}
        graph = {
            f"e{i}": [str(k) for k in range(8) if mask & (1 << k)] for i, mask in enumerate(masks)
        }
        graph["unknown"] = ["missing"]
        out = independence.analyze(graph, origins, list(graph), failed=["7"])
        chosen = [masks[int(k[1:])] for k in out["selected"]]
        assert out["unknown"] == ["unknown"] and len(chosen) == out["lower"]
        assert all(not m & 128 and all(not m & n for n in chosen[:j]) for j, m in enumerate(chosen))
        optimal = max(dp.values())
        assert out["lower"] <= optimal <= out["upper"]
        if out["optimal"] or len(masks) <= 16:
            assert out["lower"] == optimal
        loose += int(out["lower"] != optimal)
    return loose


if __name__ == "__main__":
    rng = Random(371544)
    check_schedule(rng)
    misses = check_sets(rng)
    data = {
        "seed": 371544,
        "slot_models": 120,
        "packing_models": 600,
        "invalid_bounds": 0,
        "incorrect_optimal_claims": 0,
        "feasible_below_optimum": misses,
    }
    print(json.dumps(data))
    Path(__file__).with_suffix(".json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )
