"""Run with python -m research.program.t76_perf, emitting JSON to stdout."""

import json
import platform
import statistics
import time
from fractions import Fraction
from importlib.metadata import version
from itertools import combinations

from backend.engines import adaptive, independence, topology
from backend.engines.preview import Preview, Scenario, preview_action, simulate_scenario
from tests.independent.test_topology import exhaustive


def measure(candidate, reference):
    assert candidate() == reference()
    methods = (candidate, reference)
    samples = [[], []]
    for repetition in range(13):
        for index in [0, 1] if repetition % 2 == 0 else [1, 0]:
            method = methods[index]
            start = time.perf_counter_ns()
            method()
            elapsed = (time.perf_counter_ns() - start) / 1e6
            if repetition >= 2:
                samples[index].append(elapsed)

    def summary(measurements):
        ordered = sorted(measurements)
        return {
            "median_ms": statistics.median(measurements),
            "min_ms": min(measurements),
            "max_ms": max(measurements),
            "p10_ms": ordered[1],
            "p90_ms": ordered[-2],
            "samples_ms": measurements,
        }

    return {
        "candidate": summary(samples[0]),
        "reference": summary(samples[1]),
        "equal_results": True,
    }


weights = dict.fromkeys("abcd", 1)
costs = dict(zip("abcd", [1, 3, 2, 4]))
probs = dict(zip("abcd", map(Fraction, ["0.2", "0.8", "0.4", "0.7"])))


def adaptive_run():
    policy = adaptive.adaptive_policy(weights, costs, probs, 2)
    return adaptive.policy_cost(weights, costs, probs, 2, policy)


def dp_run():
    return adaptive._dp(list(weights), costs, probs, weights, 2, (), {}, 250000)[0]


ev = {
    str(i): set(x)
    for i, x in enumerate(["ab", "bc", "cd", "de", "ef", "fa", "ac", "bd", "ce", "df", "ae", "bf"])
}


def brute():
    return max(
        len(g)
        for k in range(13)
        for g in combinations(ev, k)
        if sum(len(ev[i]) for i in g) == len(set().union(*(ev[i] for i in g)))
    )


tasks = {
    str(i): {
        "parents": [str(i - 1)] if i in (2, 4) else [],
        "options": {
            "a": {"duration": i % 3 + 1, "cost": i + 1},
            "b": {"duration": 2, "cost": 6 - i},
        },
    }
    for i in range(5)
}


def sat():
    r = topology.solve(tasks, 12, 30, seconds=1)
    assert r["status"] == "optimal"
    return r["total_cost"], r["makespan"]


spec = Preview.model_validate(
    {
        "resources": {
            str(i): {"version": "v1", "parents": [str(i - 1)] if i else [], "cost_micros": 1}
            for i in range(128)
        },
        "authorized": list(map(str, range(128))),
        "budget_micros": 128,
        "alternatives": {
            str(i): {str(k): {"expected": "v1", "replacement": "v2"} for k in range(i, i + 16)}
            for i in range(8)
        },
        "scenarios": {str(i): {"unavailable": [str(i * 10)]} for i in range(8)},
    }
)


def reference_preview():
    return {
        "scope": "declared_dependencies_only",
        "can_execute": False,
        "alternatives": {
            name: {
                label: simulate_scenario(spec, changes, s)
                for label, s in {"nominal": Scenario(), **spec.scenarios}.items()
            }
            for name, changes in spec.alternatives.items()
        },
    }


report = {
    "protocol": "same inputs, same process, alternating order, 2 warmups + 11 measured pairs, in-memory only",
    "python": platform.python_version(),
    "platform": platform.platform(),
    "ortools": version("ortools"),
    "cases": {},
}
report["cases"]["adaptive"] = dict(
    measure(adaptive_run, dp_run),
    candidate_method="k_of_n policy evaluated by exact expectation",
    reference_method="Bellman DP",
    units=4,
    expected_cost=str(adaptive_run()),
)
report["cases"]["independence"] = dict(
    measure(lambda: independence.disjoint(ev)["lower"], brute),
    candidate_method="certified packing",
    reference_method="exhaustive subsets",
    units=12,
    optimum=brute(),
)
report["cases"]["topology"] = dict(
    measure(sat, lambda: exhaustive(tasks, 12, 30)),
    candidate_method="CP-SAT",
    reference_method="exhaustive assignments and orders",
    units=5,
    optimum=sat(),
)
report["cases"]["preview"] = dict(
    measure(lambda: preview_action(spec), reference_preview),
    candidate_method="shared impact cache",
    reference_method="fresh graph and impact cache for each scenario",
    resources=128,
    alternatives=8,
    scenarios=9,
)
report["limits"] = [
    "One fixed synthetic input per engine; no population-level performance claim.",
    "Adaptive policy expectation is exponential offline evaluation, not next-action latency.",
    "Preview reference is isolated scenario evaluation, not an external simulator.",
    "Times exclude HTTP, PostgreSQL, model calls, billing and network. No token or monetary saving measured.",
]
print(json.dumps(report))
