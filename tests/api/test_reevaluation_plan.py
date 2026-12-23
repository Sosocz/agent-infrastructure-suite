"""Astra V6 conditional cost planning, with no certification side effect."""

from itertools import product
from random import Random

from backend.engines.audit import reevaluation_plan


def test_bounded_planner_against_exhaustive_cost_oracle():
    rng = Random(188)
    for _ in range(32):
        strata = {
            str(i): {
                "mass_ppm": 125000,
                "transported_upper_ppm": rng.choice([None, 100000, 500000]),
                "fresh_target_ppm": rng.choice([0, 100000, 300000]),
                "cost_micros": rng.randrange(0, 20),
            }
            for i in range(8)
        }
        cap = rng.choice([100000, 300000, 500000])
        options = []
        for choices in product((False, True), repeat=8):
            loss, cost = 0, 0
            for row, take in zip(strata.values(), choices, strict=True):
                u = row["transported_upper_ppm"]
                loss += row["mass_ppm"] * (
                    row["fresh_target_ppm"] if take else 1000000 if u is None else u
                )
                cost += row["cost_micros"] if take else 0
            if loss <= cap * 1000000:
                options.append(cost)
        result = reevaluation_plan(strata, cap)
        assert result["authorizes_action"] is False
        if not options:
            assert result["status"] == "infeasible"
            continue
        optimum = min(options)
        assert result["cost_lower_bound_micros"] <= optimum <= result["cost_micros"]
        if result["status"] == "optimal":
            assert result["cost_micros"] == optimum
        assert result["planned_loss_numerator"] <= result["target_loss_numerator"]


def test_reevaluation_without_optional_solver(monkeypatch):
    import builtins

    original = builtins.__import__

    def without_solver(name, *args, **kwargs):
        if name == "ortools.sat.python":
            raise ImportError("optional solver unavailable")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_solver)
    rows = {
        "a": {
            "mass_ppm": 500000,
            "transported_upper_ppm": None,
            "fresh_target_ppm": 0,
            "cost_micros": 7,
        },
        "b": {
            "mass_ppm": 500000,
            "transported_upper_ppm": None,
            "fresh_target_ppm": 0,
            "cost_micros": 9,
        },
    }
    plan = reevaluation_plan(rows, 400000)
    assert plan["status"] == "feasible" and plan["method"] == "greedy"
    assert plan["selected"] == ["a", "b"] and plan["cost_micros"] == 16
    assert plan["cost_lower_bound_micros"] == 9
    assert plan["planned_loss_numerator"] == 0


def test_audit_planner_api_and_mcp(api):
    from ais_client import Client
    from ais_client.mcp import call_tool
    from fastapi.testclient import TestClient

    from backend.core import issue
    from backend.main import app
    from tests.api.test_sdk_products import Bridge

    spec = {
        "request_id": "targeted",
        "cap_ppm": 200000,
        "strata": {
            "known": {
                "mass_ppm": 500000,
                "transported_upper_ppm": 100000,
                "fresh_target_ppm": 100000,
                "cost_micros": 900,
            },
            "unknown": {"mass_ppm": 500000, "fresh_target_ppm": 200000, "cost_micros": 70},
        },
    }
    grant = {"modules": ("audit",)}
    stored = api("POST", "audit/reevaluation-plan", spec, **grant)
    result = stored["result"]
    assert result["selected"] == ["unknown"] and result["status"] == "optimal"
    assert result["cost_micros"] == 70 and result["planned_loss_numerator"] == 150000000000
    assert api("GET", "audit/reevaluation-plan/" + stored["id"], **grant) == stored
    assert api("POST", "audit/reevaluation-plan", spec, **grant) == stored
    api("POST", "audit/reevaluation-plan", spec | {"cap_ppm": 100000}, code=409, **grant)
    api("POST", "audit/reevaluation-plan", spec, role="observer", code=403, **grant)
    api("POST", "audit/reevaluation-plan", spec, modules=("verify",), code=403)
    bad = spec | {"request_id": "bad", "strata": {"known": spec["strata"]["known"]}}
    api("POST", "audit/reevaluation-plan", bad, code=422, **grant)
    _, key = issue(api.org, "manager", ["audit"])
    with (
        TestClient(app) as transport,
        Client("http://127.0.0.1", key, transport=Bridge(transport)) as client,
    ):
        response = call_tool(client, "ais_audit_reevaluation_plan", spec)
        assert not response["isError"]
        plan = response["structuredContent"]
        assert plan["result"] == result
        assert client.audit_campaign.reevaluation_result(plan["id"]) == plan
