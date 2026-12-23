"""Compare the V6 cover and production witness against OR-Tools on explicit sets."""

import json
from collections import defaultdict
from random import Random
from statistics import median
from time import perf_counter_ns, process_time_ns

import ortools
from ortools.sat.python import cp_model

from backend.engines.independence import analyze, disjoint


def reference(sets):
    model = cp_model.CpModel()
    rows = defaultdict(list)
    variables = []
    for name, labels in sets.items():
        var = model.new_bool_var(name)
        variables.append(var)
        for label in sorted(labels):
            rows[label].append(var)
    for row in rows.values():
        model.add_at_most_one(row)
    model.maximize(sum(variables))
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.max_time_in_seconds = 2
    status = solver.solve(model)
    if status != cp_model.OPTIMAL:
        raise RuntimeError(solver.status_name(status))
    return sum(solver.value(v) for v in variables)


def cases():
    rng = Random(20261215)
    for _ in range(500):
        yield (
            "shared10",
            {
                str(i): set(rng.sample([str(j) for j in range(10)], rng.randint(1, 5)))
                for i in range(rng.randint(17, 40))
            },
        )
    for n in range(17, 65):
        yield "disjoint", {str(i): {str(i)} for i in range(n)}
        yield "hub", {str(i): {str(i), "hub"} for i in range(n)}
        yield "cycle", {str(i): {str(i), str((i + 1) % n)} for i in range(n)}
        yield "sparse", {str(i): {str(i), str(i + n), str(rng.randrange(4 * n))} for i in range(n)}


def run():
    report = {}
    timings = defaultdict(list)
    for name, sets in cases():
        t = perf_counter_ns()
        out = disjoint(sets)
        mid = perf_counter_ns()
        optimum = reference(sets)
        finish = perf_counter_ns()
        timings[name].append((mid - t, finish - mid))
        hits = set(out["hitting_set"])
        old = out["cardinality_bound"]
        cap = min(old, len(hits))
        chosen = [sets[i] for i in out["selected"]]
        assert all(hits & roots for roots in sets.values())
        assert len(set.union(*chosen)) == sum(map(len, chosen))
        assert len(chosen) == out["lower"] <= optimum <= out["upper"] <= cap <= old
        row = report.setdefault(
            name,
            {
                "n": 0,
                "strict": 0,
                "old_slack": 0,
                "cover_slack": 0,
                "final_slack": 0,
                "certified": 0,
            },
        )
        row["n"] += 1
        row["strict"] += cap < old
        row["old_slack"] += old - optimum
        row["cover_slack"] += cap - optimum
        row["final_slack"] += out["upper"] - optimum
        row["certified"] += out["optimal"]
    for name, pairs in timings.items():
        report[name]["mean_elapsed_us_engine_cp_sat"] = [
            round(sum(series) / len(series) / 1000, 1) for series in zip(*pairs, strict=True)
        ]
    return report


def ceiling():
    # 512 proofs + 3584 registered leaves, 16384 edges and expanded incidences.
    origins = {str(i): str(i) for i in range(3584)}
    graph = {f"e{i}": [str((32 * i + j) % 3584) for j in range(32)] for i in range(512)}
    times = []
    for _ in range(15):
        start = process_time_ns()
        result = analyze(graph, origins, list(graph))
        times.append(process_time_ns() - start)
    assert result["lower"] == result["upper"] == 112
    return {
        "runs": len(times),
        "median_cpu_ms": median(times) / 1e6,
        "sum_cpu_ms": sum(times) / 1e6,
        "optimum": 112,
    }


if __name__ == "__main__":
    print(
        json.dumps(
            {"ortools": ortools.__version__, "cases": run(), "api_limits": ceiling()}, indent=2
        )
    )
