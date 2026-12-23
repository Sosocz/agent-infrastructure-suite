"""Composition, artifact binding and transaction isolation on the public product routes."""

from fractions import Fraction
from hashlib import sha256
from math import comb
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.independent.test_concurrency import race
from tests.independent.test_sampling_oracle import oracle


def request(risk="0.025"):
    artifacts = {s: sha256(s.encode()).hexdigest() for s in ["a", "b", "c"]}
    return {
        "job": {"items": dict.fromkeys(artifacts, 1), "critical": ["c"]},
        "contract": {
            "minimum_coverage": "0.5",
            "certification": {
                "mode": "statistical",
                "risk_limit": risk,
                "campaign": {
                    "family": "invoices",
                    "budget": "0.05",
                    "revision": "batch1",
                    "criterion_sha256": "f" * 64,
                    "artifacts": artifacts,
                },
            },
        },
    }


def create(api, spec, **kw):
    return api("POST", "contracts/missions", spec, **kw)


def test_separate_keys_single_campaign_across_concurrent_draws(api):
    from backend.core import issue
    from backend.main import app

    spec = request()
    jobs = [create(api, spec)["id"] for _ in range(6)]
    paths = [f"contracts/{job}/audit/start" for job in jobs]
    manager = {"X-API-Key": issue(api.org, "manager")[1]}
    with TestClient(app) as client:
        assert race(client, paths, manager, [None] * 6) == [200, 200] + [409] * 4
    states = [api("GET", f"contracts/{job}/audit") for job in jobs]
    assert sum(s["audit_started"] for s in states) == 2
    for s in states:
        assert s["campaign"]["spent"] == "0.05"
        assert s["campaign"]["remaining"] == "0"
        assert s["campaign"]["draws"] == 2
    blocked = next(s for s in states if not s["audit_started"])
    assert "seed" not in blocked
    assert (
        api("POST", f"contracts/{blocked['job_id']}/audit/start", code=409)["detail"]
        == "risk_budget_exhausted"
    )
    other = uuid4().hex
    job = create(api, spec, tenant=other)["id"]
    assert api("POST", f"contracts/{job}/audit/start", tenant=other)["campaign"]["draws"] == 1


def test_manifest_and_risk_cannot_change(api):
    spec = request()
    policy = spec["contract"]["certification"]["campaign"]
    job = create(api, spec)["id"]
    start = f"contracts/{job}/audit/start"
    for field, value in [("budget", "0.06"), ("family", "alias"), ("revision", "new")]:
        original = policy[field]
        policy[field] = value
        create(api, spec, code=409)
        policy[field] = original
    policy["artifacts"]["c"] = "0" * 64
    create(api, spec, code=409)
    del policy["artifacts"]["c"]
    create(api, spec, code=422)
    create(api, request("0.051"), code=422)

    def observe(tag, item, digest, code, status="success"):
        proof = {"item": item, "status": status, "sha256": digest}
        event = {"job_id": job, "event_id": tag, "data": {"items": [proof]}}
        return api("POST", "events", event, role="observer", code=code)

    observe("before", "a", "0" * 64, 409)
    initial = api("POST", start)
    assert initial["campaign"]["spent"] == "0.025"
    assert initial["campaign"]["draws"] == 1
    api("POST", start, code=409)
    assert api("GET", f"contracts/{job}/audit")["seed"] == initial["seed"]
    for s in ["a", "c"]:
        observe(s, s, "0" * 64, 409)
        observe(s, s, sha256(s.encode()).hexdigest(), 200)
    observe("bad", "b", "0" * 64, 409, "failed")
    observe("bad", "b", sha256(b"b").hexdigest(), 200, "failed")
    api("POST", f"jobs/{job}/close")
    assert api("GET", f"jobs/{job}/replay")["matches"]


@pytest.mark.parametrize(
    "prior,expected",
    [
        ((1, 1), Fraction(12739588907, 4327577364110)),
        ((1, 9), Fraction(13464705607, 618225337730)),
    ],
)
def test_repeated_same_false_claim(prior, expected):
    # Count full binary strings by the first crossing prefix. Completions are equiprobable.
    alive = {0: 1}
    wrong = 0
    for t in range(1, 101):
        nxt = {}
        for count, ways in alive.items():
            for k in (count, count + 1):
                if k > 10 or t - k > 90:
                    continue
                state = oracle(100, 9, Fraction(1, 20), t, k, prior)
                if state == "certified":
                    wrong += ways * comb(100 - t, 10 - k)
                elif state == "continue":
                    nxt[k] = nxt.get(k, 0) + ways
        alive = nxt
    p = Fraction(wrong, comb(100, 10))
    assert p == expected
    assert p < Fraction(1, 20) < 1 - (1 - p) ** 20


def test_strata_precommit_and_joint_verdict(api):
    from backend.core import issue
    from tests.independent.test_assurance_v6 import prepare

    kid, key = issue(api.org, "observer", ["audit"])
    payload = prepare("audit", kid) | {
        "critical": [],
        "strata": {
            "left": {"items": ["a"], "tolerance": 0, "risk": "0.01"},
            "right": {"items": ["b"], "tolerance": 0, "risk": "0.015"},
        },
    }
    opts = {"modules": ("audit",)}
    for change in ({"items": ["a"]}, {"risk": "0.016"}, {"tolerance": 1}):
        groups = payload["strata"]
        bad = groups | {"right": groups["right"] | change}
        api("POST", "audit/prepare", payload | {"strata": bad}, code=422, **opts)
    result = api("POST", "audit/prepare", payload, **opts)
    base = "audit/" + result["id"]
    initial = api("POST", base + "/start", **opts)
    assert initial["state"] == "continue"
    assert initial["campaign"]["spent"] == "0.025"
    assert len(initial["strata"]) == 2
    from backend.main import app

    with TestClient(app) as client:
        event = {
            "event_id": "obs",
            "job_id": result["id"],
            "scope": result["scope"],
            "data": {"items": [{"item": k, "status": "success", "sha256": k * 64} for k in "ab"]},
        }
        response = client.post("/v1/audit/observe", headers={"X-API-Key": key}, json=event)
        assert response.status_code == 200, response.text
    report = api("POST", base + "/finalize", **opts)
    assert report["certification"]["state"] == "proved"
    assert report["decision"] == "accept"
