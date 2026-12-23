"""T72-C2. Public Audit, real isolated PostgreSQL, one-shot failures and concurrent starts."""

from copy import deepcopy
from hashlib import sha256

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from tests.independent.test_concurrency import race


def manifest(observer):
    return {
        "observer": observer,
        "request_id": "initial",
        "critical": ["z"],
        "consent": True,
        "minimum_coverage": "0.75",
        "risk_limit": "0.025",
        "campaign": {
            "criterion_sha256": "c" * 64,
            "family": "invoices",
            "revision": "batch1",
            "budget": "0.025",
            "artifacts": {s: sha256(s.encode()).hexdigest() for s in "abcdz"},
        },
        "strata": {
            "one": {"items": ["a", "b"], "risk": "0.02", "tolerance": 1},
            "two": {"items": ["c", "d"], "risk": "0.005", "tolerance": 0},
        },
    }


@pytest.fixture
def audit_api(api):
    from backend.core import issue
    from backend.main import app

    observer, key = issue(api.org, "observer", ["audit"])
    spec = manifest(observer)
    with TestClient(app, headers={"X-API-Key": key}) as client:

        def manager(path, body=None, code=200):
            method = "GET" if path.endswith("/status") else "POST"
            return api(method, "audit/" + path, body, modules=("audit",), code=code)

        def observe(job, event, labels, code=200):
            items = [
                {"item": name, "status": state}
                | ({} if state == "skipped" else {"sha256": spec["campaign"]["artifacts"][name]})
                for name, state in labels.items()
            ]
            data = {
                "job_id": job["id"],
                "scope": job["scope"],
                "event_id": event,
                "data": {"items": items},
            }
            response = client.post("/v1/audit/observe", json=data)
            assert response.status_code == code, response.text
            return response.json()

        yield spec, manager, observe


@pytest.mark.parametrize("critical", [False, True])
def test_gap_no_replacement_fixed_labels_and_critical(audit_api, critical):
    spec, manager, observe = audit_api
    manager("prepare", spec | {"consent": False}, 422)
    for change in (
        {"items": ["z", "d"]},
        {"items": ["d", "d"]},
        {"items": ["b", "d"]},
        {"risk": "0.005000001"},
        {"risk": "0.0000000001"},
        {"tolerance": 1},
        {"tolerance": 2},
    ):
        bad = deepcopy(spec)
        bad["strata"]["two"].update(change)
        manager("prepare", bad, 422)
    job = manager("prepare", spec)
    path = job["id"]
    assert observe(job, "too_soon", {"z": "success"}, 409)["detail"] == "draw_required"
    assert manager(path + "/finalize", code=409)["detail"] == "draw_required"
    undrawn = manager(path + "/status")["audit"]
    assert not undrawn["audit_started"] and "seed" not in undrawn
    assert undrawn["campaign"]["draws"] == 0
    start = manager(path + "/start")
    seed = bytes.fromhex(start["seed"])
    assert sha256(seed).hexdigest() == start["seed_digest"]
    order = sorted("abcd", key=lambda item: sha256(seed + item.encode()).digest())
    assert start["next_items"] == order
    labels = dict.fromkeys(order, "success") | {order[0]: "skipped"}
    assert observe(job, "later", labels) == {"duplicate": False}
    assert observe(job, "later", labels) == {"duplicate": True}
    paused = manager(path + "/status")["audit"]
    assert paused["checked"] == paused["defects"] == 0 and paused["next_items"] == order
    assert all(g["checked"] == 0 for g in paused["strata"].values())
    conflict = {order[0]: "success", order[1]: "failed"}
    assert observe(job, "conflict", conflict, 409)["detail"] == "audit_label_fixed"
    assert manager(path + "/status")["audit"] == paused
    observe(job, "first", {order[0]: "success"})
    if critical:
        observe(job, "separate", {"z": "success"})
    final = manager(path + "/finalize")
    assert final["certification"]["population"] == 4
    assert final["certification"]["checked"] == 4
    assert final["certification"]["state"] == "proved"
    assert (final["decision"] == "accept") == critical
    assert final["coverage"]["critical_missing"] == ([] if critical else ["z"])


def test_one_charge_rollback_concurrent_start_lost_reply(api, audit_api, monkeypatch):
    from backend import sampling
    from backend.core import issue
    from backend.main import app

    spec, manager, _ = audit_api
    jobs = [manager("prepare", spec | {"request_id": s})["id"] for s in ("first", "second")]

    def abort_after_charge(body):
        assert "audit" not in body
        raise HTTPException(503, "fixture_after_charge")

    with monkeypatch.context() as patch:
        patch.setattr(sampling, "start", abort_after_charge)
        assert manager(jobs[0] + "/start", code=503)["detail"] == "fixture_after_charge"
    initial = manager(jobs[0] + "/status")["audit"]
    assert initial["campaign"]["spent"] == "0" and not initial["audit_started"]
    assert initial["campaign"]["draws"] == 0
    calls = []

    def counted(body, draw=sampling.start):
        result = draw(body)
        calls.append(result)
        return result

    monkeypatch.setattr(sampling, "start", counted)
    _, manager_key = issue(api.org, "manager", ["audit"])
    paths = ["audit/" + job + "/start" for job in jobs]
    with TestClient(app) as client:
        # Keep only HTTP statuses; both callers must recover from the public status route.
        assert race(client, paths, {"X-API-Key": manager_key}, [None] * 2) == [200, 409]
    for job in jobs:
        state = manager(job + "/status")["audit"]
        assert state["campaign"]["draws"] == 1
        assert state["campaign"]["spent"] == "0.025" and state["campaign"]["remaining"] == "0"
        reason = manager(job + "/start", code=409)["detail"]
        if state["audit_started"]:
            assert reason == "audit_started"
            assert {k: state[k] for k in ("seed", "seed_digest")} == calls[0]
        else:
            assert reason == "risk_budget_exhausted" and "seed" not in state
        assert manager(job + "/status")["audit"] == state
    assert len(calls) == 1


def test_family_binding_alias_limit_and_real_new_batch(audit_api):
    spec, manager, _ = audit_api

    def prepare(name, **changes):
        body = spec | {"request_id": name, "campaign": spec["campaign"] | changes}
        return body

    def first_charge(body):
        job = manager("prepare", body)
        audit = manager(job["id"] + "/start")
        assert audit["risk_scope"] == "campaign" and audit["campaign"]["draws"] == 1
        return audit["campaign"]["population_sha256"]

    original = first_charge(spec)
    artifacts = spec["campaign"]["artifacts"]
    permuted = dict(reversed(artifacts.items()))
    for body in (
        prepare("alias", family="alias"),
        prepare("alias2", family="alias", artifacts=permuted),
        prepare("revision", revision="batch2"),
    ):
        assert manager("prepare", body, 409)["detail"] == "audit_family_conflict"
    same = manager("prepare", prepare("permuted", artifacts=permuted))
    assert manager(same["id"] + "/start", code=409)["detail"] == "risk_budget_exhausted"
    distinct = first_charge(prepare("next", family="next", artifacts=artifacts | {"a": "0" * 64}))
    assert original != distinct
    # Characterize the current limit. These counts cannot establish a semantic lifetime risk.
    renamed = prepare(
        "renamed", family="fresh", artifacts={"r" + k: v for k, v in artifacts.items()}
    )
    renamed["critical"] = ["rz"]
    renamed["strata"] = {
        k: g | {"items": ["r" + item for item in g["items"]]} for k, g in spec["strata"].items()
    }
    assert first_charge(renamed) not in (original, distinct)
