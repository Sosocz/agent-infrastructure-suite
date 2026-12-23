"""Compare installed OR-Tools releases on unchanged, deterministic AIS workloads."""

import json
from importlib.metadata import version
from random import Random
from statistics import median
from time import perf_counter_ns

from backend.engines.topology import solve


def main():
    rng = Random(621)
    samples = []
    for n in (5, 12, 24):
        tasks = {
            str(i): {
                "parents": [str(i - 1)] if i and i % 3 == 0 else [],
                "options": {
                    a: {"duration": rng.randint(1, 5), "cost": rng.randint(1, 8)}
                    for a in ("x", "y", "z")
                },
            }
            for i in range(n)
        }
        solve(tasks, n * 5, n * 8, seconds=0.5)
        times = []
        statuses = []
        for _ in range(5):
            start = perf_counter_ns()
            result = solve(tasks, n * 5, n * 8, seconds=0.5)
            times.append(perf_counter_ns() - start)
            statuses.append(
                [
                    result["status"],
                    result["total_cost"],
                    result["makespan"],
                    result["objective_bound"],
                ]
            )
        samples.append(
            {"tasks": n, "results": statuses, "samples_ns": times, "median_ms": median(times) / 1e6}
        )
    print(
        json.dumps(
            {"ortools": version("ortools"), "protobuf": version("protobuf"), "cases": samples},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
