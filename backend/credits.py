"""Platform request credits. External-provider DEMO reservations use their separate ledger."""

import json
import os
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException


def cost(limits, product):
    rates = limits.get("credit_costs")
    return 0 if rates is None else rates.get(product, 1)


def wallet(ctx):
    row = (
        ctx.sql("SELECT balance,granted,consumed FROM billing_wallets WHERE org=:org")
        .mappings()
        .one_or_none()
    )
    return dict(row) if row else {"balance": 0, "granted": 0, "consumed": 0}


def change(ctx, delta, product, reference, entry_id=None):
    """Same transaction as admission or checkout settlement. Wallet row serializes all changes."""
    if delta < 0 and entry_id is None:
        # Metering already suppresses logical replays. An atomic conditional UPDATE
        # serializes concurrent debits without a separate balance read or initialization.
        result = (
            ctx.sql(
                """UPDATE billing_wallets SET balance=balance+:delta, consumed=consumed-:delta
               WHERE org=:org AND balance>=-:delta
               RETURNING balance,granted,consumed""",
                delta=delta,
            )
            .mappings()
            .one_or_none()
        )
        if result is None:
            raise HTTPException(402, "insufficient_credits")
        ctx.sql(
            """INSERT INTO billing_credit_entries(org,id,delta,product,reference)
               VALUES(:org,:id,:delta,:product,:reference)""",
            id=uuid4().hex,
            delta=delta,
            product=product,
            reference=reference,
        )
        return dict(result)
    ctx.sql("INSERT INTO billing_wallets(org) VALUES(:org) ON CONFLICT DO NOTHING")
    row = ctx.sql("SELECT * FROM billing_wallets WHERE org=:org FOR UPDATE").mappings().one()
    ident = entry_id or uuid4().hex
    previous = ctx.sql(
        "SELECT delta,product,reference FROM billing_credit_entries WHERE org=:org AND id=:id",
        id=ident,
    ).first()
    if previous:
        if tuple(previous) != (delta, product, reference):
            raise HTTPException(409, "credit_entry_conflict")
        return wallet(ctx)
    if row["balance"] + delta < 0:
        raise HTTPException(402, "insufficient_credits")
    if row["granted"] + max(0, delta) > 10**15 or row["consumed"] + max(0, -delta) > 10**15:
        raise HTTPException(409, "credit_limit")
    ctx.sql(
        """INSERT INTO billing_credit_entries(org,id,delta,product,reference)
               VALUES(:org,:id,:delta,:product,:reference)""",
        id=ident,
        delta=delta,
        product=product,
        reference=reference,
    )
    ctx.sql(
        """UPDATE billing_wallets SET balance=balance+:delta,
               granted=granted+:granted, consumed=consumed+:consumed WHERE org=:org""",
        delta=delta,
        granted=max(0, delta),
        consumed=max(0, -delta),
    )
    return wallet(ctx)


def history(ctx, offset, limit):
    rows = ctx.sql(
        """SELECT id,delta,product,reference,created_at FROM billing_credit_entries
                    WHERE org=:org ORDER BY created_at DESC,id LIMIT :limit OFFSET :offset""",
        limit=limit,
        offset=offset,
    ).mappings()
    return [dict(r) for r in rows]


def require_local_test():
    from backend.core import engine

    url = engine.url
    if (
        os.getenv("AIS_PAYMENT_MODE") != "local_test"
        or os.getenv("AIS_DEV_MODE") != "1"
        or not (url.database or "").endswith("_test")
        or url.host not in ("127.0.0.1", "localhost", "::1")
        or any(
            k.lower() in {"host", "hostaddr", "service", "servicefile", "dbname", "port"}
            for k in url.query
        )
    ):
        raise HTTPException(503, "test_payments_disabled")


def test_catalog():
    require_local_test()
    path = os.getenv("AIS_TEST_BILLING_FILE")
    if not path:
        raise HTTPException(503, "test_prices_not_configured")
    catalog = json.loads(Path(path).read_text(encoding="utf-8"))
    for kind in ("credits", "subscriptions"):
        if type(catalog.get(kind)) is not dict:
            raise ValueError("invalid test billing catalogue")
        for name, spec in catalog[kind].items():
            if (
                not isinstance(name, str)
                or not name
                or len(name) > 40
                or set(spec) != {"credits", "amount_micros"}
            ):
                raise ValueError("invalid test billing item")
            if any(type(spec[k]) is not int or not 0 <= spec[k] <= 10**12 for k in spec):
                raise ValueError("invalid test billing price")
            if kind == "credits" and spec["credits"] <= 0:
                raise ValueError("empty credit pack")
    return catalog


def create_checkout(ctx, request_id, kind, selection):
    require_local_test()
    from backend import billing

    previous = (
        ctx.sql(
            "SELECT * FROM billing_checkouts WHERE org=:org AND request_id=:rid", rid=request_id
        )
        .mappings()
        .one_or_none()
    )
    if previous:
        if (previous["kind"], previous["selection"]) != (kind, selection):
            raise HTTPException(409, "checkout_request_conflict")
        return dict(previous)
    catalog = test_catalog()
    group = catalog["credits" if kind == "credits" else "subscriptions"]
    if selection not in group or (kind == "subscription" and selection not in billing.plans()):
        raise HTTPException(422, "unknown_test_purchase")
    price = group[selection]
    return dict(
        ctx.sql(
            """INSERT INTO billing_checkouts
               (org,id,request_id,kind,selection,credits,amount_micros)
               VALUES(:org,:id,:rid,:kind,:selection,:credits,:amount)
               RETURNING *""",
            id=uuid4().hex,
            rid=request_id,
            kind=kind,
            selection=selection,
            credits=price["credits"],
            amount=price["amount_micros"],
        )
        .mappings()
        .one()
    )


def settle_test(ctx, ident, outcome):
    require_local_test()
    row = (
        ctx.sql("SELECT * FROM billing_checkouts WHERE org=:org AND id=:id FOR UPDATE", id=ident)
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "not_found")
    if row["state"] != "pending":
        if row["state"] != outcome:
            raise HTTPException(409, "checkout_outcome_conflict")
        return dict(row)
    if outcome == "paid":
        if row["kind"] == "subscription":
            from backend import billing

            billing.plan(row["selection"])
            previous = ctx.sql("SELECT plan FROM organizations WHERE id=:org").scalar_one()
            ctx.sql("UPDATE organizations SET plan=:plan WHERE id=:org", plan=row["selection"])
            ctx.sql(
                """INSERT INTO plan_changes(org,plan_from,plan_to,actor)
                       VALUES(:org,:old,:new,:source)""",
                old=previous,
                new=row["selection"],
            )
        if row["credits"]:
            change(ctx, row["credits"], "test_payment", ident, entry_id="checkout:" + ident)
    return dict(
        ctx.sql(
            """UPDATE billing_checkouts SET state=:outcome WHERE org=:org AND id=:id
                          RETURNING *""",
            outcome=outcome,
            id=ident,
        )
        .mappings()
        .one()
    )
