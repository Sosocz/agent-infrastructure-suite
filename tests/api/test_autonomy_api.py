"""Permits against a live ladder: separation of duties, revocation by demotion, audits."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

ACTION = "d" * 64
PROOF = "e" * 64


@pytest.fixture
def world(db):
    from backend.core import issue
    from backend.main import app

    org = uuid4().hex
    keys = {
        name: issue(org, role, ("audit",))
        for name, role in {
            "boss": "manager",
            "second": "manager",
            "agent": "manager",
            "observer": "observer",
            "stranger": "observer",
        }.items()
    }
    client = TestClient(app)

    def call(who, method, path, body=None, code=200):
        r = client.request(
            method, "/v1/audit/autonomy" + path, json=body, headers={"X-API-Key": keys[who][1]}
        )
        assert r.status_code == code, (path, r.text)
        return r.json()

    spec = {
        "request_id": "ladder",
        "agent": keys["agent"][0],
        "observer": keys["observer"][0],
        "capability": "refund",
        "model_revision": "m1",
        "risk_ppm": 100_000,
        "alarm_run": 100,
        "evidence_ttl_seconds": 3600,
        "levels": [
            {"name": "small", "max_failure_ppm": 300_000, "max_loss": 10, "audit_ppm": 1_000_000},
            {
                "name": "large",
                "max_failure_ppm": 100_000,
                "max_loss": 1000,
                "audit_ppm": 1_000_000,
                "irreversible": True,
            },
        ],
    }
    ident = call("boss", "POST", "", spec)["id"]
    assert call("boss", "POST", "", spec)["id"] == ident
    call("boss", "POST", "", spec | {"capability": "other"}, code=409)
    call("boss", "POST", "", spec | {"request_id": "x", "observer": keys["boss"][0]}, code=422)
    call("boss", "POST", "", spec | {"request_id": "x", "observer": keys["agent"][0]}, code=422)

    def permit(loss=1, reversible=True, who="boss", code=200, **kw):
        body = {
            "request_id": uuid4().hex,
            "action_sha256": ACTION,
            "loss": loss,
            "reversible": reversible,
        } | kw
        return call(who, "POST", f"/{ident}/permits", body, code)

    def finish(outcome="success", **kw):
        p = permit(**kw)
        if p["state"] == "awaiting_approval":
            call("second", "POST", f"/{ident}/permits/{p['id']}/approve")
        call("boss", "POST", f"/{ident}/permits/{p['id']}/redeem", {"action_sha256": ACTION})
        return call("observer", "POST", f"/{ident}/observe", close(p, outcome))

    def close(p, outcome):
        return {"permit": p["id"], "outcome": outcome, "evidence_sha256": PROOF}

    call.id, call.permit, call.finish, call.close, call.org, call.spec = (
        ident,
        permit,
        finish,
        close,
        org,
        spec,
    )
    return call


def climb(call, level):
    for _ in range(200):
        if call.finish()["level"] == level:
            return
    pytest.fail("never promoted")


def test_local_executor_requires_redemption(world):
    from hashlib import sha256

    from ais_client import Autonomy

    class Transport:
        def _call(self, method, path, body):
            return world("boss", method, path.removeprefix("audit/autonomy"), body)

    payload = b"refund:invoice-123:1"
    permit = world.permit(action_sha256=sha256(payload).hexdigest())["id"]
    world("second", "POST", f"/{world.id}/permits/{permit}/approve")
    effects = []
    Autonomy(Transport()).execute(world.id, permit, payload, effects.append)
    assert effects == [payload]
    world(
        "boss",
        "POST",
        f"/{world.id}/permits/{permit}/redeem",
        {"action_sha256": sha256(payload).hexdigest()},
        code=409,
    )


def test_supervised_start_requires_a_second_person(world):
    p = world.permit()
    path = f"/{world.id}/permits/{p['id']}"
    assert (p["mode"], p["state"], p["audited"]) == ("supervised", "awaiting_approval", True)
    world("boss", "POST", path + "/redeem", {"action_sha256": ACTION}, code=409)
    world("boss", "POST", path + "/approve", code=403)
    world("agent", "POST", path + "/approve", code=403)
    world.permit(who="agent", code=403)
    assert world("second", "POST", path + "/approve")["state"] == "authorized"
    world("boss", "POST", path + "/redeem", {"action_sha256": "0" * 64}, code=409)
    world("boss", "POST", path + "/redeem", {"action_sha256": ACTION})
    world("boss", "POST", path + "/redeem", {"action_sha256": ACTION}, code=409)
    outcome = world.close(p, "success")
    world("stranger", "POST", f"/{world.id}/observe", outcome, code=403)
    world("boss", "POST", f"/{world.id}/observe", outcome, code=403)
    receipt = world("observer", "POST", f"/{world.id}/observe", outcome)
    assert world("observer", "POST", f"/{world.id}/observe", outcome) == receipt
    world("observer", "POST", f"/{world.id}/observe", world.close(p, "failure"), code=409)


def test_promotion_then_demotion_revokes_an_issued_permit(world):
    climb(world, 1)
    granted = world.permit(loss=10)
    assert (granted["mode"], granted["state"]) == ("autonomous", "authorized")
    assert world.permit(loss=11)["mode"] == "supervised"
    assert world.permit(loss=1, reversible=False)["mode"] == "supervised"
    assert world.finish("critical")["level"] == 0
    refused = world(
        "boss",
        "POST",
        f"/{world.id}/permits/{granted['id']}/redeem",
        {"action_sha256": ACTION},
        code=409,
    )
    assert refused["detail"] == "autonomy_reduced"
    report = world("boss", "GET", f"/{world.id}")
    assert [c["type"] for c in report["journal"]] == ["promotion", "critical_incident"]
    assert report["epoch"] == 2 and report["can_execute"] is False


def test_repeated_failures_demote_and_silence_counts_as_failure(world, db):
    climb(world, 1)
    levels = [world.finish("failure")["level"] for _ in range(12)]
    assert levels[0] == 1 and levels[-1] == 0
    p = world.permit(outcome_seconds=1)
    if p["state"] == "awaiting_approval":
        world("second", "POST", f"/{world.id}/permits/{p['id']}/approve")
    world("boss", "POST", f"/{world.id}/permits/{p['id']}/redeem", {"action_sha256": ACTION})
    before = world("boss", "GET", f"/{world.id}")["total_failures"]
    with db.begin() as conn:
        conn.execute(text("SELECT pg_sleep(1.1)"))
    after = world("boss", "GET", f"/{world.id}")
    assert after["total_failures"] == before + 1
    late = world.close(p, "success")
    world("observer", "POST", f"/{world.id}/observe", late, code=409)
    listed = world("boss", "GET", f"/{world.id}/permits?state=closed&limit=1")["permits"]
    assert listed[0]["outcome"] == "unresolved"


def test_unaudited_success_is_refused_but_a_reported_failure_counts(world, monkeypatch):
    from backend.modules import autonomy

    climb(world, 1)
    monkeypatch.setattr(autonomy.secrets, "randbelow", lambda n: n)
    p = world.permit()
    assert p["audited"] is False
    world("boss", "POST", f"/{world.id}/permits/{p['id']}/redeem", {"action_sha256": ACTION})
    answer = world("observer", "POST", f"/{world.id}/observe", world.close(p, "success"), code=409)
    assert answer["detail"] == "unaudited_success_not_counted"
    units = world("boss", "GET", f"/{world.id}")["failures"]
    world("observer", "POST", f"/{world.id}/observe", world.close(p, "failure"))
    assert world("boss", "GET", f"/{world.id}")["failures"] == units + 1


def test_new_model_revision_restarts_supervised(world):
    climb(world, 1)
    body = {"model_revision": "m2", "reason": "upgrade"}
    report = world("boss", "POST", f"/{world.id}/reset", body)
    assert (report["level"], report["units"], report["model_revision"]) == (0, 0, "m2")
    assert world.permit()["mode"] == "supervised"


def test_concurrent_redemption_consumes_once(world):
    climb(world, 1)
    p = world.permit()
    path = f"/v1/audit/autonomy/{world.id}/permits/{p['id']}/redeem"
    from backend.core import issue
    from backend.main import app

    key = issue(world.org, "manager", ("audit",))[1]

    def attempt(_):
        return (
            TestClient(app)
            .post(path, json={"action_sha256": ACTION}, headers={"X-API-Key": key})
            .status_code
        )

    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(attempt, range(8)))
    assert sorted(codes) == [200] + [409] * 7
