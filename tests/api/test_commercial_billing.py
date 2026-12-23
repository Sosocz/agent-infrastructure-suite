"""Local-only checkout settlement and transactional platform-credit admission."""

import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.api.test_accounts import signup


@pytest.fixture
def commerce(web, tmp_path, monkeypatch):
    from backend import billing

    catalog = json.loads(json.dumps(billing.DEFAULT_PLANS))
    catalog["free"]["credit_costs"] = {"independence": 2}
    catalog["team"]["credit_costs"] = {"independence": 1}
    plans = tmp_path / "plans.json"
    plans.write_text(json.dumps(catalog))
    prices = tmp_path / "prices.json"
    prices.write_text(
        json.dumps(
            {
                "credits": {"small": {"credits": 5, "amount_micros": 1000000}},
                "subscriptions": {"team": {"credits": 20, "amount_micros": 5000000}},
            }
        )
    )
    monkeypatch.setenv("AIS_PLANS_FILE", str(plans))
    monkeypatch.setenv("AIS_TEST_BILLING_FILE", str(prices))
    monkeypatch.setenv("AIS_PAYMENT_MODE", "local_test")
    _, session, org = signup(web)
    key = web(
        "POST",
        f"orgs/{org}/api-keys",
        {"name": "compute", "role": "manager", "modules": ["independence"]},
        session=session,
    )["key"]

    def checkout(kind="credits", selection="small", request_id=None):
        return web(
            "POST",
            f"orgs/{org}/billing/checkouts",
            {"request_id": request_id or uuid4().hex, "kind": kind, "selection": selection},
            session=session,
        )

    return session, org, key, checkout


def request(ident=None):
    return {
        "request_id": ident or uuid4().hex,
        "graph": {"review": ["source"]},
        "origins": {"source": "document"},
        "evidence": ["review"],
    }


def test_checkout_once_replays_and_credit_admission(web, commerce):
    session, org, key, checkout = commerce
    payload = request()
    web("POST", "independence/analyze", payload, key=key, code=402)
    purchase = checkout(request_id="pack")
    assert purchase["amount_micros"] == 1000000 and purchase["credits"] == 5
    pending = web("GET", f"orgs/{org}/billing/checkouts", session=session)
    assert pending[0]["id"] == purchase["id"] and pending[0]["state"] == "pending"
    assert checkout(request_id="pack") == purchase
    for _ in range(2):
        paid = web(
            "POST",
            f"orgs/{org}/billing/checkouts/{purchase['id']}/simulate",
            {"outcome": "paid"},
            session=session,
        )
        assert paid["state"] == "paid"
    web(
        "POST",
        f"orgs/{org}/billing/checkouts/{purchase['id']}/simulate",
        {"outcome": "declined"},
        session=session,
        code=409,
    )
    web("POST", "independence/analyze", payload, key=key)
    web("POST", "independence/analyze", payload, key=key)
    balance = web("GET", f"orgs/{org}/credits", session=session)
    assert (balance["balance"], balance["granted"], balance["consumed"]) == (3, 5, 2)
    assert web("GET", f"orgs/{org}/usage", session=session)["requests"] == 1
    assert len(web("GET", f"orgs/{org}/credits/history", session=session)) == 2
    web("GET", f"orgs/{org}/usage", session=session, period="2026-99", code=422)


def test_decline_and_subscription_are_separate(web, commerce):
    session, org, _, checkout = commerce
    declined = checkout()
    web(
        "POST",
        f"orgs/{org}/billing/checkouts/{declined['id']}/simulate",
        {"outcome": "declined"},
        session=session,
    )
    assert web("GET", f"orgs/{org}/credits", session=session)["balance"] == 0
    subscription = checkout("subscription", "team")
    for _ in range(2):
        web(
            "POST",
            f"orgs/{org}/billing/checkouts/{subscription['id']}/simulate",
            {"outcome": "paid"},
            session=session,
        )
    assert web("GET", f"orgs/{org}/usage", session=session)["plan"] == "team"
    assert web("GET", f"orgs/{org}/credits", session=session)["balance"] == 20
    web("POST", f"orgs/{org}/subscription", {"plan": "free"}, session=session)
    assert web("GET", f"orgs/{org}/credits", session=session)["balance"] == 20
    web(
        "POST",
        f"orgs/{org}/billing/checkouts/{subscription['id']}/simulate",
        {"outcome": "paid"},
        session=session,
    )
    assert web("GET", f"orgs/{org}/usage", session=session)["plan"] == "free"


def test_concurrent_requests_cannot_overdraw(web, commerce):
    session, org, key, checkout = commerce
    purchase = checkout()
    web(
        "POST",
        f"orgs/{org}/billing/checkouts/{purchase['id']}/simulate",
        {"outcome": "paid"},
        session=session,
    )
    from fastapi.testclient import TestClient

    from backend.main import app

    def run(_):
        with TestClient(app) as client:
            return client.post(
                "/v1/independence/analyze", json=request(), headers={"X-API-Key": key}
            ).status_code

    with ThreadPoolExecutor(8) as pool:
        statuses = list(pool.map(run, range(8)))
    assert statuses.count(200) == 2 and statuses.count(402) == 6
    balance = web("GET", f"orgs/{org}/credits", session=session)
    assert (balance["balance"], balance["consumed"]) == (1, 4)
    assert web("GET", f"orgs/{org}/usage", session=session)["requests"] == 2


def test_isolation_runtime_and_rollback(web, commerce, db, monkeypatch):
    session, org, _, checkout = commerce
    other = signup(web)[1]
    web("GET", f"orgs/{org}/credits", session=other, code=404)
    purchase = checkout()
    web(
        "POST",
        f"orgs/{org}/billing/checkouts/{purchase['id']}/simulate",
        {"outcome": "paid"},
        session=other,
        code=404,
    )
    monkeypatch.setenv("AIS_PAYMENT_MODE", "live")
    web(
        "POST",
        f"orgs/{org}/billing/checkouts/{purchase['id']}/simulate",
        {"outcome": "paid"},
        session=session,
        code=503,
    )
    monkeypatch.setenv("AIS_PAYMENT_MODE", "local_test")
    web(
        "POST",
        f"orgs/{org}/billing/checkouts/{purchase['id']}/simulate",
        {"outcome": "paid"},
        session=session,
    )
    from backend import credits
    from backend.core import Context

    with pytest.raises(RuntimeError), db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        credits.change(Context(conn, org, "test", "manager", []), -1, "test", "interrupted")
        raise RuntimeError("interruption before commit")
    assert web("GET", f"orgs/{org}/credits", session=session)["balance"] == 5
    with pytest.raises(Exception) as exc, db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        conn.execute(text("DELETE FROM billing_credit_entries WHERE org=:org"), {"org": org})
    assert "economic_journal_immutable" in str(exc.value)
