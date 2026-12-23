"""Metering must use database time even when the application clock is skewed."""

from datetime import datetime, timedelta
from uuid import uuid4


def test_meter_and_journal_share_database_month(web, db, monkeypatch):
    from sqlalchemy import text

    from backend import billing
    from backend.core import issue

    class SkewedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) - timedelta(days=70)

    monkeypatch.setattr(billing, "datetime", SkewedClock)
    org = uuid4().hex
    _, key = issue(org, "manager")
    web("POST", "jobs", {"items": {"a": 1}}, key=key)
    with db.connect() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        period = conn.execute(
            text(
                "SELECT to_char(created_at AT TIME ZONE 'UTC','YYYY-MM') FROM usage_log WHERE org=:org"
            ),
            {"org": org},
        ).scalar_one()
        rows = conn.execute(
            text("SELECT period,count FROM usage_counters WHERE org=:org"), {"org": org}
        ).all()
        assert len(rows) == 2
        assert all(month == period and count == 1 for month, count in rows)


def test_product_preview_keeps_unconfigured_prices_and_separate_units(web, db, monkeypatch):
    from backend import billing
    from backend.core import Context, issue

    org = uuid4().hex
    kid, key = issue(org, "manager")
    web("POST", "jobs", {"items": {"a": 1}}, key=key)
    with db.begin() as conn:
        ctx = Context(conn, org, kid, "manager", list(billing.CAPABILITIES))
        ctx.sql("SELECT set_config('suite.org',:org,true)")
        unpriced = billing.preview(ctx)
        assert unpriced["product_lines"] == [
            {
                "product": "missions",
                "quantity": 1,
                "unit_requests": None,
                "price_micros": None,
                "amount_micros": None,
            }
        ]
        assert unpriced["total_micros"] is None
