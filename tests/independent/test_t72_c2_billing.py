"""T72-C2. Independent transaction boundaries using the PostgreSQL test database."""

from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

PAYLOAD = {"request_id": "sample", "graph": {}, "origins": {"a": "x"}, "evidence": ["a"]}
ROUTE = "/v1/independence/analyze"


def test_replay_during_plan_change_after_rate_admission(db, monkeypatch):
    from backend import billing
    from backend.core import Context, issue
    from backend.main import app

    org = uuid4().hex
    _, key = issue(org, "manager", ["independence"])
    monkeypatch.setenv("AIS_RATE_ORG_PER_SECOND", "100")
    monkeypatch.setitem(billing.DEFAULT_PLANS["team"], "modules", ["audit"])
    sql = Context.sql
    switched = False

    def change_after_admission(self, statement, **args):
        nonlocal switched
        if self.org == org and "set_config(" in statement and not self.conn.in_transaction():
            # The rate-limit transaction committed. Interleave a real second transaction
            # before the product transaction takes its first lock.
            with db.begin() as writer:
                writer.execute(text("SET LOCAL lock_timeout='2s'"))
                assert (
                    writer.execute(
                        text("UPDATE organizations SET plan='team' WHERE id=:org"), {"org": org}
                    ).rowcount
                    == 1
                )
            switched = True
        return sql(self, statement, **args)

    with TestClient(app, headers={"X-API-Key": key}) as client:
        assert client.post(ROUTE, json=PAYLOAD).status_code == 200
        monkeypatch.setattr(Context, "sql", change_after_admission)
        replay = client.post(ROUTE, json=PAYLOAD)
        assert switched
        assert replay.status_code == 403
        assert replay.json()["detail"] == "module_not_in_plan"


@pytest.mark.parametrize("offset", [-8, 14])
def test_meter_month_boundary_last_slot_replay_and_preview(db, monkeypatch, offset):
    from backend import billing
    from backend.core import Context, issue
    from backend.main import app

    org = uuid4().hex
    kid, key = issue(org, "manager", ["independence"])
    plan = billing.DEFAULT_PLANS["free"]
    monkeypatch.setitem(plan, "requests_per_month", 1)
    monkeypatch.setitem(plan, "monthly_price_micros", 999)
    monkeypatch.setitem(plan, "price_per_1000_requests_micros", 0)
    monkeypatch.setitem(
        plan, "product_prices", {"independence": {"unit_requests": 3, "price_micros": 7}}
    )
    before = datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=UTC)
    after = before + timedelta(microseconds=1)
    clock = before
    sql = Context.sql

    def boundary(self, statement, **args):
        if self.org == org and statement.strip() == "SELECT clock_timestamp()":
            return sql(self, "SELECT CAST(:moment AS timestamptz)", moment=clock)
        if self.org == org and "set_config(" in statement:
            sql(self, "SELECT set_config('TimeZone',:tz,true)", tz=f"Etc/GMT{-offset:+}")
        return sql(self, statement, **args)

    monkeypatch.setattr(Context, "sql", boundary)
    with TestClient(app, headers={"X-API-Key": key}) as client:
        initial = client.post(ROUTE, json=PAYLOAD)
        assert initial.status_code == 200
        assert client.post(ROUTE, json=PAYLOAD).json() == initial.json()
        next_job = PAYLOAD | {"request_id": "next"}
        assert client.post(ROUTE, json=next_job).status_code == 429
        clock = after
        assert client.post(ROUTE, json=PAYLOAD).json() == initial.json()
        assert client.post(ROUTE, json=next_job).status_code == 200
    with db.begin() as conn:
        ctx = Context(conn, org, kid, "manager", ["independence"])
        ctx.sql("SELECT set_config('suite.org',:org,true)")
        times = ctx.sql(
            "SELECT created_at FROM usage_log WHERE org=:org ORDER BY created_at"
        ).scalars()
        assert list(times) == [before, after]
        assert ctx.sql("SELECT now()").scalar_one().tzinfo.utcoffset(None) == timezone(
            timedelta(hours=offset)
        ).utcoffset(None)
        assert billing.usage(ctx)["period"] == "2027-01"
        for month in ("2026-12", "2027-01"):
            result = billing.reconcile(ctx, month)
            assert result["logged"] == result["metered"] == {"*": 1, "independence": 1}
            invoice = billing.preview(ctx, month)
            assert invoice["total_micros"] == 999
            assert invoice["product_lines"][0]["amount_micros"] == 7
