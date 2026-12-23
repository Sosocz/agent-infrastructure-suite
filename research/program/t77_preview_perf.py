"""Run python -m research.program.t77_preview_perf to emit the local paired benchmark."""

import json
import platform
from statistics import median
from time import perf_counter_ns

from backend.engines.preview import Preview, Scenario, preview_action, simulate_scenario


def workload(shape, size):
    parents = {}
    for i in range(size):
        if i == 0 or shape == "forest" and i % 4 == 0:
            dependencies = []
        elif shape == "wide":
            dependencies = ["0"]
        elif shape == "diamond" and i % 4 == 3:
            dependencies = [str(i - 2), str(i - 1)]
        elif shape == "diamond" and i % 4 in (1, 2):
            dependencies = [str(i - i % 4)]
        else:
            dependencies = [str(i - 1)]
        parents[str(i)] = dependencies
    return {
        "resources": {
            key: {"version": "v1", "parents": values, "cost_micros": 1}
            for key, values in parents.items()
        },
        "authorized": list(parents),
        "budget_micros": size,
        "alternatives": {
            str(i): {
                str(k): {"expected": "v1", "replacement": "v2"}
                for k in range(i % size, min(size, i % size + 8))
            }
            for i in range(8)
        },
        "scenarios": {str(i): {"unavailable": [str(i % size)]} for i in range(8)},
    }


def isolated(spec):
    return {
        "scope": "declared_dependencies_only",
        "can_execute": False,
        "alternatives": {
            name: {
                label: simulate_scenario(spec, changes, scenario)
                for label, scenario in {"nominal": Scenario(), **spec.scenarios}.items()
            }
            for name, changes in spec.alternatives.items()
        },
    }


def compare(raw, cold):
    validated = Preview.model_validate(raw)

    def run(method):
        spec = Preview.model_validate(raw) if cold else validated
        return method(spec)

    assert run(preview_action) == run(isolated)
    timings = [[], []]
    methods = (preview_action, isolated)
    for repetition in range(13):
        for index in (0, 1) if repetition % 2 == 0 else (1, 0):
            start = perf_counter_ns()
            run(methods[index])
            elapsed = (perf_counter_ns() - start) / 1e6
            if repetition >= 2:
                timings[index].append(elapsed)
    return {
        "candidate_median_ms": median(timings[0]),
        "reference_median_ms": median(timings[1]),
        "candidate_samples_ms": timings[0],
        "reference_samples_ms": timings[1],
        "equal_results": True,
    }


def main():
    rows = []
    for shape in ("chain", "diamond", "forest", "wide"):
        for size in (4, 32, 128):
            raw = workload(shape, size)
            rows.append(
                {
                    "shape": shape,
                    "resources": size,
                    "alternatives": 8,
                    "scenarios": 9,
                    "validated_input": compare(raw, False),
                    "including_validation": compare(raw, True),
                }
            )
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "platform": platform.platform(),
                "protocol": "two warmups then eleven alternating paired measurements per case",
                "reference": "simulate_scenario called separately for each alternative and scenario",
                "cache": "fresh Impact per preview_action call, no cache retained between calls",
                "limits": [
                    "Twelve fixed synthetic DAGs, with repeated alternatives on the smallest inputs.",
                    "Cold means model validation included. Interpreter and imports are already warm.",
                    "Times exclude HTTP, PostgreSQL, model calls and network. No production claim.",
                ],
                "cases": rows,
            }
        )
    )


if __name__ == "__main__":
    main()
