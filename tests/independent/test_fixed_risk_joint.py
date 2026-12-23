"""Independent joint-distribution oracle; no cuts or flows in the oracle."""

from itertools import product
from random import Random

import pytest

from backend.engines.topology import fixed_risk


def open_effect(graph, sources, effects, gates, failed):
    # Reachability by fixed-point iteration, independent of graph insertion order.
    available = set(graph) - (set(gates) - set(failed))
    reached = set(sources) & available
    while True:
        extra = {k for k in available if any(p in reached for p in graph[k])} - reached
        if not extra:
            return bool(reached & set(effects))
        reached.update(extra)


def joint_oracle(graph, sources, effects, risks):
    from ortools.linear_solver import pywraplp

    solver = pywraplp.Solver.CreateSolver("GLOP")
    keys = list(risks)
    states = list(product((False, True), repeat=len(keys)))
    masses = [solver.NumVar(0, 1, f"mass_{i}") for i in range(len(states))]
    solver.Add(sum(masses) == 1)
    for j, k in enumerate(keys):
        solver.Add(sum(v for v, state in zip(masses, states) if state[j]) <= risks[k] / 1e6)
    bad = [
        open_effect(graph, sources, effects, keys, [k for k, f in zip(keys, state) if f])
        for state in states
    ]
    solver.Maximize(sum(v for v, event in zip(masses, bad) if event))
    assert solver.Solve() == solver.OPTIMAL
    return solver.Objective().Value()


def test_fixed_risk_against_all_joint_states():
    pytest.importorskip("ortools")
    rng = Random(6615)
    for _ in range(160):
        keys = list("abcdef")[: rng.randint(1, 6)]
        graph = {k: [p for p in keys[:i] if rng.random() < 0.4] for i, k in enumerate(keys)}
        sources = rng.sample(keys, rng.randint(1, len(keys)))
        effects = rng.sample(keys, rng.randint(1, len(keys)))
        risks = {
            k: rng.choice([0, 1, 100000, 500000, 900000, 1000000])
            for k in keys
            if rng.random() < 0.8
        }
        actual = fixed_risk(graph, sources, effects, risks)
        expected = joint_oracle(graph, sources, effects, risks)
        assert actual["worst_open_path_ppm"] / 1e6 == pytest.approx(expected, abs=1e-8), (
            graph,
            sources,
            effects,
            risks,
            actual,
            expected,
        )
        if actual["cut"] is not None:
            assert not open_effect(graph, sources, effects, actual["cut"], [])
            assert actual["cut_capacity_ppm"] == sum(risks[k] for k in actual["cut"])


def test_shared_gate_is_one_random_variable():
    pytest.importorskip("ortools")
    graph = {"s": [], "a": ["s"], "b": ["a"], "c": ["a"], "t": ["b", "c"]}
    risks = {"a": 100000, "b": 900000, "c": 900000}
    assert joint_oracle(graph, ["s"], ["t"], risks) == pytest.approx(0.1)
    assert fixed_risk(graph, ["s"], ["t"], risks)["worst_open_path_ppm"] == 100000
