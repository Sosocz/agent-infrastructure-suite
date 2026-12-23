"""Compare integer allocation with an exact classical budget-indexed DP."""

import json
from fractions import Fraction
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter

from backend.engines.allocation import Allocation, allocate


def reference(spec):
    # Independent DP keyed by the exact accumulated cost; no dominance pruning.
    best = {0: Fraction(0)}
    transitions = 0
    total_weight = sum(s.weight for s in spec.strata.values())
    for cell in spec.strata.values():
        options = [
            (
                (n - cell.current) * cell.unit_cost,
                Fraction(cell.weight, total_weight) ** 2
                * Fraction(cell.variance_upper_ppm, 1_000_000 * n),
            )
            for n in range(max(1, cell.current), cell.maximum + 1)
        ]
        next_best = {}
        for used, old in best.items():
            for cost, component in options:
                if used + cost > spec.budget:
                    break
                transitions += 1
                value = old + component
                if used + cost not in next_best or value < next_best[used + cost]:
                    next_best[used + cost] = value
        best = next_best
    return min(best.values()), transitions


def main():
    rng = Random(7839)
    rows = []
    for size, budget in ((4, 30), (8, 80), (16, 150)):
        for equal in (True, False):
            cells = {
                f"s{i}": {
                    "weight": rng.randint(1, 25),
                    "current": rng.randint(1, 5),
                    "maximum": rng.randint(10, 25),
                    "unit_cost": 3 if equal else rng.randint(1, 11),
                }
                for i in range(size)
            }
            spec = Allocation(
                unit="observations", strata=cells, budget=budget, max_transitions=1_000_000
            )
            expected, transitions = reference(spec)
            result = allocate(spec)
            assert result["status"] == "optimal" and Fraction(result["variance_upper"]) == expected
            times = {"classical_dp": [], "allocation": []}
            for i in range(7):
                order = [("classical_dp", reference), ("allocation", allocate)]
                if i % 2:
                    order.reverse()
                for name, fn in order:
                    start = perf_counter()
                    value = fn(spec)
                    times[name].append(perf_counter() - start)
                    assert (
                        value[0] if name == "classical_dp" else Fraction(value["variance_upper"])
                    ) == expected
            rows.append(
                {
                    "strata": size,
                    "budget": budget,
                    "equal_cost": equal,
                    "method": result["method"],
                    "variance": str(expected),
                    "transitions_classical_dp": transitions,
                    "transitions_allocation": result["transitions"],
                    "seconds": times,
                    "speedup": median(times["classical_dp"]) / median(times["allocation"]),
                }
            )
    data = {
        "seed": 7839,
        "warmup_pairs": 1,
        "timed_pairs": 7,
        "scope": "pure Python on six synthetic fixed input designs; exact objective equality",
        "cases": rows,
    }
    output = Path(__file__).with_name("results") / "allocation-t85.json"
    output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    for row in rows:
        print(row["strata"], row["equal_cost"], row["method"], round(row["speedup"], 2))


if __name__ == "__main__":
    main()
