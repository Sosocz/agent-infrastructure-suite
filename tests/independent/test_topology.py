from itertools import permutations, product
from random import Random

import pytest

from backend.engines.topology import solve


def exhaustive(tasks, deadline, budget):
    # Enumerate assignments and serial priority orders. Every feasible schedule
    # has a topological start order. Left shifting that order cannot worsen its finish.
    best = None
    for order in permutations(tasks):
        if any(order.index(p) >= i for i, t in enumerate(order) for p in tasks[t]["parents"]):
            continue
        for agents in product(*(tasks[t]["options"] for t in order)):
            ready, done, cost = {}, {}, 0
            for t, a in zip(order, agents, strict=True):
                spec = tasks[t]["options"][a]
                start = max([ready.get(a, 0)] + [done[p] for p in tasks[t]["parents"]])
                ready[a] = done[t] = start + spec["duration"]
                cost += spec["cost"]
            candidate = (cost, max(done.values()))
            if cost <= budget and candidate[1] <= deadline and (best is None or candidate < best):
                best = candidate
    return best


def test_small_topologies_against_exhaustive_enumeration():
    pytest.importorskip("ortools")
    rng = Random(3915)
    for _ in range(60):
        tasks = {}
        for i in range(rng.randint(1, 5)):
            tasks[str(i)] = {
                "parents": [p for p in tasks if rng.random() < 0.3],
                "options": {
                    a: {"duration": rng.randint(1, 5), "cost": rng.randint(0, 8)} for a in "ab"
                },
            }
        deadline, budget = rng.randint(3, 14), rng.randint(2, 26)
        want = exhaustive(tasks, deadline, budget)
        result = solve(tasks, deadline, budget)
        if want is None:
            assert result["status"] == "infeasible" and result["schedule"] is None
            continue
        assert result["status"] == "optimal"
        assert result["relative_gap"] == 0 and result["probabilities"] is None
        assert (result["total_cost"], result["makespan"]) == want
        schedule = result["schedule"]
        for t, slot in schedule.items():
            assert slot["end"] - slot["start"] == tasks[t]["options"][slot["agent"]]["duration"]
            assert all(schedule[p]["end"] <= slot["start"] for p in tasks[t]["parents"])
            assert all(
                slot["agent"] != other["agent"]
                or slot["start"] >= other["end"]
                or slot["end"] <= other["start"]
                for k, other in schedule.items()
                if k != t
            )


def test_constraints_reject_invalid_or_cyclic_input():
    for parents, options in [
        (["a"], {"x": {"duration": 1, "cost": 1}}),
        (["missing"], {"x": {"duration": 1, "cost": 1}}),
        ([], {}),
        ([], {"x": {"duration": True, "cost": 1}}),
        ([], {"x": {"duration": 1, "cost": -1}}),
    ]:
        with pytest.raises(ValueError):
            solve({"a": {"parents": parents, "options": options}}, 5, 8)


def test_unknown_preserves_only_validated_witness(monkeypatch):
    cp = pytest.importorskip("ortools.sat.python.cp_model")
    monkeypatch.setattr(cp.CpSolver, "solve", lambda *_: cp.UNKNOWN)
    tasks = {
        "b": {"parents": ["a"], "options": {"x": {"duration": 3, "cost": 2}}},
        "a": {"parents": [], "options": {"x": {"duration": 2, "cost": 3}}},
        "c": {"parents": [], "options": {"y": {"duration": 1, "cost": 1}}},
    }
    out = solve(tasks, 5, 6)
    assert out["solver_status"] == "unknown" and out["status"] == "feasible"
    assert out["solution_source"] == "earliest_finish" and out["objective"] == 41
    assert out["objective_bound"] == 41 and out["relative_gap"] == 0
    assert out["schedule"]["b"] == {"start": 2, "end": 5, "agent": "x"}
    for deadline, budget in [(4, 6), (5, 5)]:
        rejected = solve(tasks, deadline, budget)
        assert rejected["status"] == "unknown" and rejected["schedule"] is None


def test_pareto_contention_and_truncation():
    pytest.importorskip("ortools")
    from backend.engines.topology import pareto

    tasks = {
        k: {
            "parents": ["a"] if k == "c" else [],
            "options": {"slow": {"duration": 3, "cost": 1}, "fast": {"duration": 1, "cost": 5}},
        }
        for k in "abc"
    }
    expected = {exhaustive(tasks, d, 20) for d in range(1, 10)} - {None}
    result = pareto(tasks, 9, 20, seconds=5)
    assert result["complete"]
    assert {(p["total_cost"], p["makespan"]) for p in result["points"]} == expected
    assert not pareto(tasks, 9, 20, max_points=1)["complete"]
    assert pareto(tasks, 1, 20)["points"] == []


def test_independent_tasks_use_exact_small_assignment_without_solver(monkeypatch):
    import builtins

    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name.startswith("ortools"):
            raise AssertionError("small exact path imported solver")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    tasks = {
        str(i): {
            "parents": [],
            "options": {
                "a": {"duration": i + 1, "cost": i},
                "b": {"duration": 4 - i, "cost": 3 - i},
            },
        }
        for i in range(4)
    }
    for deadline in range(1, 11):
        for budget in (0, 3, 6, 12):
            expected = exhaustive(tasks, deadline, budget)
            result = solve(tasks, deadline, budget)
            if expected is None:
                assert result["status"] == "infeasible"
            else:
                assert (result["total_cost"], result["makespan"]) == expected
                assert result["objective_bound"] == result["objective"]
                assert result["solution_source"] == "assignment_enumeration"
