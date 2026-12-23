"""Access-control invariants against a dedicated PostgreSQL database."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.api.test_accounts import PASSWORD, signup


def invite(web, owner, org, user, role):
    email, session, _ = user
    result = web("POST", f"orgs/{org}/invitations", {"email": email, "role": role}, session=owner)
    return web(
        "POST",
        "account/invitations/accept",
        {"token": result["invitation"]["token"]},
        session=session,
    )


def test_console_action_boundary(web, db):
    from backend.main import app

    _, owner, org = signup(web)
    viewer = signup(web)
    invite(web, owner, org, viewer, "viewer")
    headers = {
        "Authorization": "Bearer " + owner,
        "X-AIS-Organization": org,
        "X-AIS-Console-Action": "manager",
    }
    with TestClient(app) as c:

        def post(path, body, code=200, extra=None):
            response = c.post("/v1/" + path, json=body, headers=headers | (extra or {}))
            assert response.status_code == code, (path, response.text)
            return response.json()

        create = {"items": {"a": 1}}
        post("jobs", create, 403, {"Authorization": "Bearer " + viewer[1]})
        post("jobs", create, 401, {"Authorization": "Bearer ais_sess_invalid"})
        post("jobs", create, 403, {"X-AIS-Console-Action": ""})
        combined = {"job": create, "contract": {}}
        post("contracts/missions", combined, 403, {"Authorization": "Bearer " + viewer[1]})
        post("contracts/missions", combined, 403, {"X-AIS-Console-Action": ""})
        post("contracts/missions", combined)
        job = post("jobs", create)["id"]
        post("contracts", {"job_id": job})
        for path in ("events", "coverage/events", "economics/events", "failures/attempts"):
            post(path, {"job_id": job, "event_id": "e", "data": {"review": True}}, 403)
        assert not post(f"jobs/{job}/close", {})["contract"]["valid"]
        post("contracts", {"job_id": job}, 409)
    assert web("GET", f"orgs/{org}/usage", session=owner)["requests"] == 4
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": viewer[2]})
        for table in (
            "console_log",
            "resources",
            "usage_counters",
            "events",
            "plan_changes",
            "request_rate",
        ):
            assert not conn.execute(
                text(f"SELECT 1 FROM {table} WHERE org=:org"), {"org": org}
            ).first()
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        assert conn.execute(text("SELECT count(*) FROM console_log")).scalar() == 4


@pytest.mark.parametrize("value", ["-1", "broken", str(2**63)])
def test_bad_limit_fails_closed(api, monkeypatch, value):
    monkeypatch.setenv("AIS_RATE_KEY_PER_SECOND", value)
    assert api("GET", "jobs", code=503)["detail"] == "invalid_rate_configuration"


def test_key_and_org_rate_windows(web, monkeypatch):
    from backend import billing
    from backend.main import app

    current = [100]
    monkeypatch.setattr(billing, "window_second", lambda ctx: current[0])
    monkeypatch.setenv("AIS_RATE_KEY_PER_SECOND", "1")
    monkeypatch.setenv("AIS_RATE_ORG_PER_SECOND", "2")
    _, owner, org = signup(web)
    _, other, other_org = signup(web)

    def create(session=owner, tenant=org):
        return web(
            "POST",
            f"orgs/{tenant}/api-keys",
            {"name": "tests", "role": "reader", "modules": ["coverage"]},
            session=session,
        )["key"]

    a, b, c, d = create(), create(), create(), create(other, other_org)
    with TestClient(app) as client:
        for key, code in [(a, 200), (a, 429), (b, 200), (c, 429), (d, 200)]:
            answer = client.get("/v1/jobs", headers={"X-API-Key": key})
            assert answer.status_code == code
            if code == 429:
                assert answer.headers["Retry-After"] == "1"
                assert answer.json() == {"detail": "rate_limited"}
    assert web("GET", f"orgs/{org}/usage", session=owner)["requests"] == 2
    current[0] += 1
    web("GET", "jobs", key=a)
    assert web("GET", f"orgs/{org}/usage", session=owner)["requests"] == 3


@pytest.mark.parametrize("event", ["leave", "viewer"])
def test_keys_stop_on_loss_of_membership(web, event):
    _, owner, org = signup(web)
    user = signup(web)
    invite(web, owner, org, user, "developer")
    session = user[1]
    member = web("GET", "account/me", session=session)["user"]["id"]
    key = web(
        "POST",
        f"orgs/{org}/api-keys",
        {"role": "reader", "modules": ["coverage"], "name": "test"},
        session=session,
    )
    web("GET", "jobs", key=key["key"])
    if event == "leave":
        web("DELETE", f"orgs/{org}/members/{member}", session=session)
    else:
        web("PATCH", f"orgs/{org}/members/{member}", {"role": "viewer"}, session=owner)
    web("GET", "jobs", key=key["key"], code=401)
    assert web("GET", f"orgs/{org}/api-keys", session=owner)[0]["revoked"]


def test_login_cutoff_and_redaction(web, caplog):
    from backend.accounts import LOCKOUT_ATTEMPTS

    email, session, org = signup(web)
    denied = "wrong-" + uuid4().hex
    for _ in range(LOCKOUT_ATTEMPTS):
        failure = web("POST", "account/login", {"email": email, "password": denied}, code=401)
        assert failure == {"detail": "invalid_credentials"}
    web("POST", "account/login", {"email": email, "password": PASSWORD}, code=429)
    detail = web(
        "POST",
        f"orgs/{org}/api-keys",
        {"name": "k", "role": "illegal", "modules": [denied]},
        session=session,
        code=422,
    )
    assert denied not in str(detail)
    for value in (denied, session, PASSWORD):
        assert value not in caplog.text


def test_mixed_plan_filters_shared_mission_routes(web, monkeypatch):
    from backend import billing

    _, owner, org = signup(web)

    def key(modules):
        return web(
            "POST",
            f"orgs/{org}/api-keys",
            {"role": "manager", "modules": modules, "name": "test"},
            session=owner,
        )["key"]

    old = key(["coverage", "contracts", "economics"])
    revoked_module = key(["economics"])
    web("POST", "jobs", {"items": {"a": 1}}, key=old)
    monkeypatch.setitem(billing.DEFAULT_PLANS["free"], "modules", ["coverage"])
    rows = web("GET", "jobs", key=old)
    assert "costs" not in rows[0]
    web("GET", "jobs", key=revoked_module, code=403)
