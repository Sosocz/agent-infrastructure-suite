"""Check public analysis semantics against independent witnesses."""

import pytest


def test_provenance_overlap_chain_and_incomplete_alias(api):
    args = {
        "graph": {"a": ["x"], "b": ["x", "y"], "c": ["y"], "d": ["z", "missing"]},
        "origins": {"x": "X", "y": "Y", "z": "Y"},
        "request_id": "chain",
        "evidence": ["d", "c", "b", "a"],
    }
    opts = {"modules": ("independence",)}
    result = api("POST", "independence/analyze", args, **opts)["result"]
    assert result["selected"] == ["a", "c"] and result["unknown"] == ["d"]
    assert result["shared"]["Y"] == ["b", "c", "d"]
    api("POST", "independence/analyze", args | {"failed": ["Y"]}, code=409, **opts)
    new = args | {"request_id": "failure", "failed": ["Y"]}
    revised = api("POST", "independence/analyze", new, **opts)["result"]
    assert revised["affected"] == ["b", "c", "d"] and revised["selected"] == ["a"]


def test_zero_cost_precedence_and_replay(api):
    pytest.importorskip("ortools")
    tasks = {
        n: {"options": {n: {"duration": 1, "cost": 0}}, "parents": p}
        for n, p in [("c", ["a", "b"]), ("b", []), ("a", [])]
    }
    args = {"request_id": "zero", "tasks": tasks, "deadline": 2, "budget": 0}
    opts = {"modules": ("topology",)}
    saved = api("POST", "topology/solve", args, **opts)
    result = saved["result"]
    assert result["status"] == result["solver_status"] == "optimal"
    assert result["total_cost"] == 0 and result["objective_bound"] == result["objective"] == 2
    assert result["schedule"]["c"]["start"] == 1
    assert api("POST", "topology/solve", args, **opts) == saved
    api("POST", "topology/solve", args | {"deadline": 1}, code=409, **opts)
    api("POST", "topology/solve", args | {"deadline": True}, code=422, **opts)
    api("POST", "topology/solve", args, role="observer", code=403, **opts)
