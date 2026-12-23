"""T72-C2. Independent packing witnesses, optimization certificates and admission limits."""

from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from random import Random
from threading import Barrier, Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.engines import independence, topology
from tests.independent.test_topology import exhaustive


def max_provenance():
    # 3,584 sources and 512 evidence nodes. 112 disjoint blocks of 32 sources,
    # repeated exactly to fill the edge and materialized-origin limits.
    graph = {f"p{i}": [f"r{32 * (i % 112) + j}" for j in range(32)] for i in range(512)}
    return {
        "graph": graph,
        "origins": {f"r{i}": f"x{i}" for i in range(3584)},
        "evidence": list(graph),
    }


def max_schedule():
    # Exactly 1,024 options. The first job exercises the per-job limit of 64.
    # A chain forces makespan >= 128. Agent 0 witnesses cost 0 and makespan 128.
    tasks = {
        str(i): {
            "parents": [str(i - 1)] if i else [],
            "options": {
                str(j): {"duration": 1 + j % 3, "cost": j}
                for j in range(64 if i == 0 else 8 if i <= 71 else 7)
            },
        }
        for i in range(128)
    }
    assert sum(len(v["options"]) for v in tasks.values()) == 1024
    return {"tasks": tasks, "deadline": 128, "budget": 1000000000}


def check_packing(report, eligible, optimum):
    selected, hits = report["selected"], report["hitting_set"]
    assert set(selected) <= eligible.keys()
    assert len(set(selected)) == len(selected) == report["lower"]
    assert all(eligible[i].isdisjoint(eligible[j]) for i, j in combinations(selected, 2))
    assert len(set(hits)) == len(hits)
    assert all(group.intersection(hits) for group in eligible.values())
    assert (
        len(selected) <= optimum <= report["upper"] <= min(len(hits), report["cardinality_bound"])
    )
    assert report["optimal"] == (report["lower"] == report["upper"])
    assert report["scope"] == "disjoint_on_recorded_origins"


def test_max_provenance_and_boundary_rejections():
    spec = max_provenance()
    data = {k: {spec["origins"][p] for p in v} for k, v in spec["graph"].items()}
    report = independence.analyze(**spec)
    check_packing(report, data, 112)
    assert report["optimal"] and report["lower"] == 112
    with pytest.raises(ValueError, match="graph_limit"):
        independence.analyze(**(spec | {"evidence": spec["evidence"] + ["extra"]}))
    with pytest.raises(ValueError, match="graph_limit"):
        independence.analyze(**(spec | {"origins": spec["origins"] | {"extra": "origin"}}))
    with pytest.raises(ValueError, match="invalid_edges"):
        independence.analyze(
            **(spec | {"graph": spec["graph"] | {"p0": spec["graph"]["p0"] + ["r33"]}})
        )
    with pytest.raises(ValueError):
        independence.analyze({"first": ["second"], "second": ["first"]}, {"leaf": "X"}, ["leaf"])


def test_packing_cpsat_with_aliases_unknowns_failures_and_permutations():
    cp = pytest.importorskip("ortools.sat.python.cp_model")
    rng = Random(7202)
    methods, gaps = set(), 0
    for i in range(60):
        width = (7, 9, 17)[i % 3]
        roots = [f"s{j}" for j in range(width)]
        origins = {f"leaf{j}": roots[j % width] for j in range(2 * width)}
        graph = {
            f"p{j}": rng.sample(list(origins), rng.randint(2, 5))
            for j in range(12 if i % 3 == 0 else 24)
        }
        groups = {k: {origins[s] for s in v} for k, v in graph.items()}
        graph["partial"] = ["leaf0", "missing"]
        graph["inherited"] = ["partial"]
        failed = ["s0"] if i % 2 else []
        eligible = {k: v for k, v in groups.items() if not v.intersection(failed)}
        model = cp.CpModel()
        take = {k: model.new_bool_var(k) for k in eligible}
        for source in roots:
            model.add_at_most_one([take[k] for k, v in eligible.items() if source in v])
        model.maximize(sum(take.values()))
        solver = cp.CpSolver()
        solver.parameters.num_workers = 1
        assert solver.solve(model) == cp.OPTIMAL
        optimum = sum(solver.value(x) for x in take.values())
        report = independence.analyze(graph, origins, list(graph), failed)
        check_packing(report, eligible, optimum)
        methods.add(report["method"])
        gaps += not report["optimal"]
        assert report["unknown"] == ["inherited", "partial"]
        assert set(report["affected"]) == (graph.keys() - eligible.keys() if failed else set())
        assert report == independence.analyze(
            {k: v[::-1] for k, v in reversed(graph.items())},
            dict(reversed(origins.items())),
            list(reversed(graph)),
            failed,
        )
        check_packing(independence.disjoint(eligible, limit=1), eligible, optimum)
    assert methods == {"enumeration", "mask_dp", "bounds"} and gaps > 0


def check_schedule(result, tasks, deadline, budget, optimum):
    if result["status"] in {"unknown", "infeasible"}:
        assert result["schedule"] is None and result["objective"] is None
        assert result["objective_bound"] is None and result["relative_gap"] is None
        assert result["status"] == "unknown" or optimum is None
        return
    assert optimum is not None
    slots = result["schedule"]
    assert slots.keys() == tasks.keys()
    cost = 0
    for name, slot in slots.items():
        spec = tasks[name]["options"][slot["agent"]]
        assert type(slot["start"]) is type(slot["end"]) is int
        assert 0 <= slot["start"] < slot["end"] <= deadline
        assert slot["end"] - slot["start"] == spec["duration"]
        assert all(slots[p]["end"] <= slot["start"] for p in tasks[name]["parents"])
        cost += spec["cost"]
    for a, b in combinations(slots.values(), 2):
        if a["agent"] == b["agent"]:
            assert a["end"] <= b["start"] or b["end"] <= a["start"]
    assert cost == result["total_cost"] <= budget
    duration = max(s["end"] for s in slots.values())
    assert duration == result["makespan"]
    target = optimum[0] * (deadline + 1) + optimum[1]
    objective = cost * (deadline + 1) + duration
    assert objective == result["objective"]
    bound = result["objective_bound"]
    assert 0 <= result["analytical_bounds"]["objective"] <= bound <= target <= objective
    assert result["relative_gap"] == pytest.approx((objective - bound) / objective)
    if result["solver_status"] == "optimal":
        assert (cost, duration) == optimum and bound == objective
    if result["solver_status"] == "unknown":
        assert result["status"] == "feasible" and result["solution_source"] != "cp_sat"
        assert bound == result["analytical_bounds"]["objective"]


def test_integer_frontiers_every_deadline_and_real_short_stops():
    pytest.importorskip("ortools")
    rng = Random(7203)
    for i in range(20):
        tasks = {}
        for j in range(2 + i % 3):
            tasks[str(j)] = {
                "parents": [k for k in tasks if rng.random() < 0.3],
                "options": {
                    a: {"duration": rng.randint(1, 4), "cost": rng.randint(0, 7)} for a in "xy"
                },
            }
        budget = rng.randint(5, 24)
        reference = {d: exhaustive(tasks, d, budget) for d in range(1, 12)}
        result = topology.pareto(tasks, 11, budget, seconds=4)
        assert result["complete"]
        pairs = [(r["total_cost"], r["makespan"]) for r in result["points"]]
        assert pairs == sorted(set(reference.values()) - {None})
        for row in result["points"]:
            d = row["deadline"]
            check_schedule(row, tasks, d, budget, reference[d])
        for hints in (True, False):
            stopped = topology.solve(tasks, 11, budget, seconds=1e-9, use_hint=hints)
            check_schedule(stopped, tasks, 11, budget, reference[11])
    # Cost near the schema maximum, objective still exactly representable in binary64.
    tasks = {
        "one": {
            "parents": [],
            "options": {
                "x": {"duration": 1000000, "cost": 999999999},
                "y": {"duration": 1, "cost": 1000000000},
            },
        }
    }
    result = topology.solve(tasks, 1000000, 1000000000)
    check_schedule(result, tasks, 1000000, 1000000000, (999999999, 1000000))


def test_max_schedule_and_actual_timeout_fallback():
    pytest.importorskip("ortools")
    spec = max_schedule()
    result = topology.solve(**spec, seconds=1e-9)
    check_schedule(result, **spec, optimum=(0, 128))
    assert result["schedule"] is not None
    result = topology.solve(**spec, seconds=1e-9, use_hint=False)
    check_schedule(result, **spec, optimum=(0, 128))
    assert result["status"] == "unknown"
    spec["tasks"]["127"]["options"]["extra"] = {"cost": 0, "duration": 1}
    with pytest.raises(ValueError, match="too_many_options"):
        topology.solve(**spec)


def test_two_admitted_solves_reject_other_work_and_recover(db, monkeypatch):
    pytest.importorskip("ortools")
    from backend.core import issue
    from backend.main import app
    from backend.modules import analysis
    from tests.api.test_analysis import MODEL

    ready, release = Barrier(3, timeout=10), Event()
    original = analysis.solve
    keys = [issue(uuid4().hex, "manager", ["topology"])[1] for _ in range(3)]

    def hold(**kw):
        ready.wait()
        assert release.wait(10)
        return original(**kw)

    def call(actor, name, status=200):
        response = client.post(
            "/v1/topology/solve",
            json=MODEL | {"request_id": name},
            headers={"X-API-Key": keys[actor]},
        )
        assert response.status_code == status
        return response.json()

    with TestClient(app) as client, ThreadPoolExecutor(2) as pool:
        replay = call(2, "saved")
        with monkeypatch.context() as patch:
            patch.setattr(analysis, "solve", hold)
            futures = [pool.submit(call, i, "first") for i in range(2)]
            try:
                ready.wait()
                assert call(0, "wait", 429)["detail"] == "topology_org_busy"
                assert call(2, "retry", 429)["detail"] == "topology_busy"
                assert call(2, "saved") == replay
            finally:
                release.set()
            assert all(f.result(10)["result"]["status"] == "optimal" for f in futures)
        assert call(2, "retry")["result"]["status"] == "optimal"
