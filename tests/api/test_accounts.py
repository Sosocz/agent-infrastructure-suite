"""Self-service account plane: signup to API usage, roles, isolation, quotas, secrets at rest."""

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

PASSWORD = "correct horse battery staple"


@pytest.fixture
def web(db, monkeypatch):
    monkeypatch.setenv("AIS_DEV_MODE", "1")
    from backend.main import app

    with TestClient(app) as client:

        def call(method, path, body=None, session=None, key=None, code=200, **params):
            headers = {}
            if session:
                headers["Authorization"] = "Bearer " + session
            if key:
                headers["X-API-Key"] = key
            r = client.request(method, "/v1/" + path, json=body, headers=headers, params=params)
            assert r.status_code == code, (method, path, r.status_code, r.text)
            return r.json()

        yield call


def signup(web, org="Acme"):
    email = f"dev-{uuid4().hex[:12]}@example.test"
    out = web("POST", "account/signup", {"email": email, "password": PASSWORD, "organization": org})
    web("POST", "account/verify-email", {"token": out["email_verification"]["token"]})
    return email, out["session_token"], out["organization"]["id"]


def test_signup_to_first_api_call(web, db):
    email = f"New.User-{uuid4().hex[:8]}@Example.test"
    out = web(
        "POST", "account/signup", {"email": email, "password": PASSWORD, "organization": "Acme"}
    )
    session, org = out["session_token"], out["organization"]["id"]
    assert out["user"]["email"] == email.lower() and out["organization"]["role"] == "owner"
    web(
        "POST",
        "account/signup",
        {"email": email, "password": PASSWORD, "organization": "x"},
        code=409,
    )
    spec = {"name": "ci", "role": "manager", "modules": ["coverage", "contracts", "economics"]}
    assert (
        web("POST", f"orgs/{org}/api-keys", spec, session=session, code=403)["detail"]
        == "email_not_verified"
    )
    web("POST", "account/verify-email", {"token": out["email_verification"]["token"]})
    web("POST", "account/verify-email", {"token": out["email_verification"]["token"]}, code=400)
    key = web("POST", f"orgs/{org}/api-keys", spec, session=session)
    assert key["key"].startswith("ais_")
    job = web("POST", "jobs", {"name": "first", "items": {"a": 1, "b": 1}}, key=key["key"])
    assert web("GET", f"coverage/jobs/{job['id']}", key=key["key"])["expected"] == 2
    usage = web("GET", f"orgs/{org}/usage", session=session)
    assert usage["requests"] == 2 and usage["by_product"] == {"missions": 1, "coverage": 1}
    listed = web("GET", f"orgs/{org}/api-keys", session=session)
    assert (
        [k["id"] for k in listed] == [key["id"]]
        and "key" not in listed[0]
        and "digest" not in listed[0]
    )
    web("DELETE", f"orgs/{org}/api-keys/{key['id']}", session=session)
    web("GET", f"coverage/jobs/{job['id']}", key=key["key"], code=401)
    with db.begin() as conn:
        stored = conn.execute(
            text("SELECT password_hash FROM users WHERE email=:e"), {"e": email.lower()}
        ).scalar_one()
        dumped = json.dumps(
            [
                list(r)
                for r in conn.execute(text("SELECT * FROM api_keys WHERE org=:o"), {"o": org})
            ],
            default=str,
        )
        sessions = conn.execute(
            text("SELECT count(*) FROM sessions WHERE digest=:d"), {"d": session}
        ).scalar_one()
    assert stored.startswith("scrypt$") and PASSWORD not in stored
    assert key["key"] not in dumped and sessions == 0


def test_login_lockout_logout_and_password_change(web):
    email, first, _ = signup(web)
    web("POST", "account/login", {"email": email, "password": "wrong password!"}, code=401)
    web("POST", "account/login", {"email": "nobody-" + email, "password": PASSWORD}, code=401)
    second = web("POST", "account/login", {"email": email.upper(), "password": PASSWORD})[
        "session_token"
    ]
    web(
        "POST",
        "account/password",
        {"current_password": PASSWORD, "new_password": "another long passphrase"},
        session=first,
    )
    web("GET", "account/me", session=second, code=401)
    assert web("GET", "account/me", session=first)["user"]["email"] == email
    web("POST", "account/logout", session=first)
    web("GET", "account/me", session=first, code=401)
    web("GET", "account/me", session="ais_sess_forged", code=401)
    web("GET", "account/me", code=401)
    for _ in range(10):
        web("POST", "account/login", {"email": email, "password": "wrong password!"}, code=401)
    web("POST", "account/login", {"email": email, "password": "another long passphrase"}, code=429)


def test_organizations_are_isolated(web):
    _, alice, org_a = signup(web)
    _, mallory, org_m = signup(web, "Other")
    key = web(
        "POST",
        f"orgs/{org_a}/api-keys",
        {"name": "k", "role": "reader", "modules": ["coverage"]},
        session=alice,
    )
    for method, path in (
        ("GET", f"orgs/{org_a}"),
        ("GET", f"orgs/{org_a}/members"),
        ("GET", f"orgs/{org_a}/api-keys"),
        ("GET", f"orgs/{org_a}/usage"),
        ("GET", f"orgs/{org_a}/billing/preview"),
        ("DELETE", f"orgs/{org_a}/api-keys/{key['id']}"),
        ("DELETE", f"orgs/{org_m}/api-keys/{key['id']}"),
    ):
        web(method, path, session=mallory, code=404)
    web("POST", f"orgs/{org_a}/invitations", {"email": "x@example.test"}, session=mallory, code=404)
    assert [o["id"] for o in web("GET", "account/me", session=mallory)["organizations"]] == [org_m]


def test_roles_invitations_and_last_owner(web):
    _, owner, org = signup(web)
    dev_email, dev, _ = signup(web)
    viewer_email, viewer, _ = signup(web)
    for email, session, role in ((dev_email, dev, "developer"), (viewer_email, viewer, "viewer")):
        token = web(
            "POST", f"orgs/{org}/invitations", {"email": email, "role": role}, session=owner
        )
        web(
            "POST",
            "account/invitations/accept",
            {"token": token["invitation"]["token"]},
            session=session,
        )
    stolen = web(
        "POST", f"orgs/{org}/invitations", {"email": "someone@example.test"}, session=owner
    )
    web(
        "POST",
        "account/invitations/accept",
        {"token": stolen["invitation"]["token"]},
        session=dev,
        code=403,
    )
    spec = {"name": "k", "role": "agent", "modules": ["coverage"]}
    web("POST", f"orgs/{org}/api-keys", spec, session=viewer, code=403)
    dev_key = web("POST", f"orgs/{org}/api-keys", spec, session=dev)
    owner_key = web("POST", f"orgs/{org}/api-keys", spec, session=owner)
    web("DELETE", f"orgs/{org}/api-keys/{owner_key['id']}", session=dev, code=403)
    web("DELETE", f"orgs/{org}/api-keys/{dev_key['id']}", session=dev)
    web("POST", f"orgs/{org}/invitations", {"email": "x@example.test"}, session=dev, code=403)
    web("POST", f"orgs/{org}/api-keys", {**spec, "modules": ["nope"]}, session=owner, code=422)
    me = web("GET", "account/me", session=owner)["user"]["id"]
    web("PATCH", f"orgs/{org}/members/{me}", {"role": "admin"}, session=owner, code=409)
    web("DELETE", f"orgs/{org}/members/{me}", session=owner, code=409)
    roles = {m["email"]: m["role"] for m in web("GET", f"orgs/{org}/members", session=viewer)}
    assert roles[dev_email] == "developer" and roles[viewer_email] == "viewer"
    web("GET", f"orgs/{org}/billing/preview", session=dev, code=403)
    web("POST", f"orgs/{org}/subscription", {"plan": "team"}, session=dev, code=403)


def test_quota_plan_and_invoice_preview(web, tmp_path, monkeypatch):
    from backend import billing

    catalog = json.loads(json.dumps(billing.DEFAULT_PLANS))
    catalog["free"].update(
        requests_per_month=3, monthly_price_micros=0, price_per_1000_requests_micros=0
    )
    catalog["metered"] = {
        **catalog["free"],
        "hard_limit": False,
        "self_service": True,
        "price_per_1000_requests_micros": 500_000,
    }
    path = tmp_path / "plans.json"
    path.write_text(json.dumps(catalog), encoding="utf-8")
    monkeypatch.setenv("AIS_PLANS_FILE", str(path))
    _, owner, org = signup(web)
    key = web(
        "POST",
        f"orgs/{org}/api-keys",
        {"name": "k", "role": "manager", "modules": ["coverage"]},
        session=owner,
    )["key"]
    job = web("POST", "jobs", {"name": "q", "items": {"a": 1}}, key=key)
    web("GET", "coverage/jobs/missing-job", key=key, code=404)  # failures are not counted
    web("GET", f"coverage/jobs/{job['id']}", key=key)
    web("GET", f"coverage/jobs/{job['id']}", key=key)
    assert web("GET", f"coverage/jobs/{job['id']}", key=key, code=429)["detail"] == "quota_exceeded"
    usage = web("GET", f"orgs/{org}/usage", session=owner)
    assert (usage["requests"], usage["remaining"]) == (3, 0)
    assert web("GET", f"orgs/{org}/billing/preview", session=owner)["status"] == "preview"
    assert (
        web("POST", f"orgs/{org}/subscription", {"plan": "team"}, session=owner, code=402)["detail"]
        == "payment_setup_required"
    )
    web("POST", f"orgs/{org}/subscription", {"plan": "metered"}, session=owner)
    for _ in range(2):
        web("GET", f"coverage/jobs/{job['id']}", key=key)
    bill = web("GET", f"orgs/{org}/billing/preview", session=owner)
    assert bill["requests"] == 5 and bill["lines"][1] == {
        "item": "requests_over_quota",
        "quantity": 2,
        "amount_micros": 500_000,
    }
    assert bill["payment_provider"] is None
    assert set(web("GET", "plans")) >= {"free", "team", "enterprise", "metered"}


def test_console_session_reads_products_read_only(web):
    _, owner, org = signup(web)
    _, stranger, _ = signup(web)
    key = web(
        "POST",
        f"orgs/{org}/api-keys",
        {"name": "k", "role": "manager", "modules": ["coverage", "failures"]},
        session=owner,
    )["key"]
    job = web("POST", "jobs", {"name": "console", "items": {"a": 1}}, key=key)["id"]
    before = web("GET", f"orgs/{org}/usage", session=owner)["requests"]

    from fastapi.testclient import TestClient

    from backend.main import app

    def console(method, path, session=owner, tenant=org, code=200):
        headers = {"Authorization": "Bearer " + session, "X-AIS-Organization": tenant}
        with TestClient(app) as client:
            r = client.request(
                method, "/v1/" + path, headers=headers, json={} if method == "POST" else None
            )
        assert r.status_code == code, (path, r.text)
        return r.json()

    assert console("GET", "jobs")[0]["id"] == job
    assert console("GET", f"coverage/jobs/{job}")["expected"] == 1
    assert console("GET", "failures")["items"] == []
    console("POST", "jobs", code=403)
    console("GET", "jobs", session=stranger, code=401)
    console("GET", "jobs", tenant="org_unknown", code=401)
    console("GET", "jobs", session="ais_sess_forged", code=401)
    assert web("GET", f"orgs/{org}/usage", session=owner)["requests"] == before
