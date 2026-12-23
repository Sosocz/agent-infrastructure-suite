"""Fresh independent subset-state oracle and a replay of slot enumeration for revised engines."""

import json
from pathlib import Path
from random import Random

from backend.engines.independence import disjoint
from backend.engines.topology import analytical_bounds
from research.validation.codex1_v6 import check_schedule, slots


def run():
    rng = Random(20261215)
    gaps = [0, 0, 0]
    for _ in range(500):
        sets = {
            str(i): set(rng.sample([str(j) for j in range(10)], rng.randint(1, 5)))
            for i in range(rng.randint(17, 40))
        }
        # Subset DP by remaining capacity. For each mask remove one admissible set.
        masks = {sum(1 << int(i) for i in s) for s in sets.values()}
        dp = [0] * 1024
        for capacity in range(1, 1024):
            dp[capacity] = max(
                (1 + dp[capacity ^ s] for s in masks if s & capacity == s), default=0
            )
        exact = dp[-1]
        answer = disjoint(sets)
        h = set(answer["hitting_set"])
        assert all(h & s for s in sets.values())
        chosen = [sets[i] for i in answer["selected"]]
        assert sum(map(len, chosen)) == len(set().union(*chosen))
        assert len(chosen) == answer["lower"] <= exact <= answer["upper"]
        assert not answer["optimal"] or answer["lower"] == exact
        card = min(len(sets), len(set().union(*sets.values())) // min(map(len, sets.values())))
        for i, bound in enumerate([card, min(card, len(h)), answer["upper"]]):
            assert bound >= exact
            gaps[i] += bound - exact
    check_schedule(Random(371544))
    feasible = 0
    for _ in range(250):
        tasks = {}
        for i in range(3):
            tasks[str(i)] = {
                "parents": [p for p in tasks if rng.random() < 0.5],
                "options": {
                    a: {"cost": rng.randint(0, 40), "duration": rng.randint(1, 4)} for a in "ab"
                },
            }
        exact = slots(tasks, 6, 150)
        if exact:
            feasible += 1
            bounds = analytical_bounds(tasks, 6)
            assert bounds["cost"] <= exact[0]
            assert bounds["duration"] <= exact[1]
            assert bounds["objective"] <= 7 * exact[0] + exact[1]
    return {
        "seed": 20261215,
        "packing_cases": 500,
        "gaps_cardinality_cover_final": gaps,
        "scheduling_cases": 120,
        "schedule_seed": 371544,
        "extra_bound_cases": 250,
        "feasible": feasible,
    }


if __name__ == "__main__":
    result = run()
    print(result)
    Path(__file__).with_suffix(".json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
