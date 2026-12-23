"""Plans, entitlements, monthly quotas and usage metering. Billing is PREPARED, not connected.

No payment provider is called. Prices are configuration: they stay ``None`` until the business sets
them, and an invoice preview then reports quantities only. Default limits are technical defaults
for local and staging use, documented as such; they are not commercial commitments.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException

PRODUCTS = (
    "coverage",
    "contracts",
    "economics",
    "failures",
    "datasets",
    "transfers",
    "experiments",
    "knowledge",
)
CAPABILITIES = (*PRODUCTS, "sync", "verify", "audit", "independence", "topology")
# Shared mission routes are metered under one name.
METERED = {"jobs": "missions", "events": "missions"}

DEFAULT_PLANS = {
    "free": {
        "label": "Free",
        "modules": list(CAPABILITIES),
        "requests_per_month": 10_000,
        "hard_limit": True,
        "max_api_keys": 10,
        "self_service": True,
        "monthly_price_micros": None,
        "price_per_1000_requests_micros": None,
    },
    "team": {
        "label": "Team",
        "modules": list(CAPABILITIES),
        "requests_per_month": 1_000_000,
        "hard_limit": False,
        "max_api_keys": 100,
        "self_service": False,
        "monthly_price_micros": None,
        "price_per_1000_requests_micros": None,
    },
    "enterprise": {
        "label": "Enterprise",
        "modules": list(CAPABILITIES),
        "requests_per_month": None,
        "hard_limit": False,
        "max_api_keys": 1000,
        "self_service": False,
        "monthly_price_micros": None,
        "price_per_1000_requests_micros": None,
    },
}


def plans():
    path = os.getenv("AIS_PLANS_FILE")
    catalog = json.loads(Path(path).read_text(encoding="utf-8")) if path else DEFAULT_PLANS
    for name, plan in catalog.items():
        rates = plan.get("credit_costs")
        if rates is not None and (
            type(rates) is not dict
            or any(
                product not in {*CAPABILITIES, "missions"}
                or type(amount) is not int
                or not 0 <= amount <= 10**9
                for product, amount in rates.items()
            )
        ):
            raise ValueError("invalid credit costs")
        for product, rate in plan.get("product_prices", {}).items():
            if product not in CAPABILITIES or set(rate) != {"unit_requests", "price_micros"}:
                raise ValueError("invalid product price")
            if type(rate["unit_requests"]) is not int or rate["unit_requests"] <= 0:
                raise ValueError("invalid product unit")
            if rate["price_micros"] is not None and (
                type(rate["price_micros"]) is not int or rate["price_micros"] < 0
            ):
                raise ValueError("invalid product amount")
        if not set(plan["modules"]) <= set(CAPABILITIES):
            raise ValueError("unknown module in plan " + name)
    return catalog


def plan(name):
    catalog = plans()
    if name not in catalog:
        raise HTTPException(500, "unknown_plan")
    return catalog[name]


def period(now=None):
    return (now or datetime.now(UTC)).strftime("%Y-%m")


def _limits(ctx, module):
    name = METERED.get(module, module)
    org_plan = ctx.sql("SELECT plan FROM organizations WHERE id=:org FOR SHARE").scalar_one()
    limits = plan(org_plan)
    if name != "missions" and name not in limits["modules"]:
        raise HTTPException(403, "module_not_in_plan")
    return name, limits


def window_second(ctx):
    return ctx.sql("SELECT floor(extract(epoch from clock_timestamp()))::bigint").scalar_one()


def admit(ctx):
    """Fixed UTC seconds across workers, one bounded counter per tenant and credential."""
    try:
        limits = [
            ("*", int(os.getenv("AIS_RATE_ORG_PER_SECOND", "0"))),
            (ctx.source, int(os.getenv("AIS_RATE_KEY_PER_SECOND", "0"))),
        ]
    except ValueError as exc:
        raise HTTPException(503, "invalid_rate_configuration") from exc
    if any(not 0 <= limit < 2**63 for _, limit in limits):
        raise HTTPException(503, "invalid_rate_configuration")
    if not any(limit for _, limit in limits):
        return False
    second = window_second(ctx)
    for subject, limit in limits:
        if not limit:
            continue
        admitted = ctx.sql(
            """INSERT INTO request_rate AS r(org,subject,window_start,requests)
          VALUES(:org,:person,:second,1)
          ON CONFLICT(org,subject) DO UPDATE SET
          window_start=greatest(r.window_start,excluded.window_start),
          requests=CASE WHEN r.window_start<excluded.window_start THEN 1 ELSE r.requests+1 END
          WHERE r.window_start<excluded.window_start OR r.requests<:cap
          RETURNING requests""",
            person=subject,
            second=second,
            cap=limit,
        ).scalar_one_or_none()
        if admitted is None:
            raise HTTPException(429, "rate_limited", headers={"Retry-After": "1"})
    return True


def precheck(ctx, module, *, defer_quota=False):
    """Fail fast, without locking, when the monthly hard quota is already used up."""
    _, limits = _limits(ctx, module)
    ctx.grants = sorted(set(ctx.grants).intersection(limits["modules"]))
    if module in METERED and not {"contracts", "coverage", "economics"}.intersection(ctx.grants):
        raise HTTPException(403, "module_not_in_plan")
    quota = limits["requests_per_month"]
    if defer_quota or not limits["hard_limit"] or quota is None:
        return
    used = ctx.sql(
        "SELECT count FROM usage_counters WHERE org=:org AND period=:p AND module='*'",
        p=period(ctx.sql("SELECT clock_timestamp()").scalar_one().astimezone(UTC)),
    ).scalar_one_or_none()
    if used is not None and used >= quota:
        raise HTTPException(429, "quota_exceeded")


def meter(ctx, module):
    """Count one successful request and enforce the monthly quota, inside the request transaction.

    Raising rolls the whole transaction back, the counters included, so rejected or failed
    requests are never counted. Concurrent requests serialize on the counter row.
    """
    name, limits = _limits(ctx, module)
    recorded_at = ctx.sql("SELECT clock_timestamp()").scalar_one()
    current = period(recorded_at.astimezone(UTC))
    total = None
    for key in (name, "*"):
        total = ctx.sql(
            """INSERT INTO usage_counters(org, period, module, count) VALUES (:org, :period, :m, 1)
               ON CONFLICT (org, period, module) DO UPDATE SET count = usage_counters.count + 1
               RETURNING count""",
            period=current,
            m=key,
        ).scalar_one()
    quota = limits["requests_per_month"]
    # Hard limit: refuse. Soft limit: serve and report the overage on the invoice preview.
    if limits["hard_limit"] and quota is not None and total > quota:
        raise HTTPException(429, "quota_exceeded")

    from backend import credits

    charge = credits.cost(limits, name)
    if charge:
        credits.change(ctx, -charge, name, ctx.source)
    return recorded_at


def usage(ctx, month=None):
    month = month or period(ctx.sql("SELECT clock_timestamp()").scalar_one().astimezone(UTC))
    rows = ctx.sql(
        "SELECT module, count FROM usage_counters WHERE org=:org AND period=:p", p=month
    ).all()
    counts = {m: c for m, c in rows if m != "*"}
    total = next((c for m, c in rows if m == "*"), 0)
    org_plan = ctx.sql("SELECT plan FROM organizations WHERE id=:org").scalar_one()
    quota = plan(org_plan)["requests_per_month"]
    return {
        "period": month,
        "plan": org_plan,
        "requests": total,
        "by_product": counts,
        "quota": quota,
        "remaining": None if quota is None else max(0, quota - total),
    }


def preview(ctx, month=None):
    """Invoice preview from metered usage. Amounts only where prices are configured."""
    used = usage(ctx, month)
    limits = plan(used["plan"])
    base = limits["monthly_price_micros"]
    unit = limits["price_per_1000_requests_micros"]
    included = limits["requests_per_month"]
    lines = [{"item": "subscription", "plan": used["plan"], "amount_micros": base}]
    overage = 0 if included is None else max(0, used["requests"] - included)
    lines.append(
        {
            "item": "requests_over_quota",
            "quantity": overage,
            "amount_micros": None if unit is None else -(-overage // 1000) * unit,
        }
    )
    priced = all(line["amount_micros"] is not None for line in lines)
    product_lines = []
    for product, quantity in sorted(used["by_product"].items()):
        rate = limits.get("product_prices", {}).get(product)
        unit = rate["unit_requests"] if rate else None
        price = rate["price_micros"] if rate else None
        product_lines.append(
            {
                "product": product,
                "quantity": quantity,
                "unit_requests": unit,
                "price_micros": price,
                "amount_micros": None if price is None else -(-quantity // unit) * price,
            }
        )
    return {
        **used,
        "product_lines": product_lines,
        "currency": "EUR",
        "lines": lines,
        "total_micros": sum(line["amount_micros"] for line in lines) if priced else None,
        "status": "preview" if priced else "prices_not_configured",
        "payment_provider": None,
    }


def reconcile(ctx, month):
    """Compare counters with successful machine calls and console writes in one snapshot."""
    ctx.allow("manager")
    start = datetime.strptime(month, "%Y-%m").replace(tzinfo=UTC)
    end = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    rows = ctx.sql(
        """WITH entries AS (
            SELECT split_part(operation, ' ', 2) AS module FROM usage_log
              WHERE org=:org AND created_at>=:start AND created_at<:end
            UNION ALL
            SELECT split_part(operation, '/', 3) FROM console_log
              WHERE org=:org AND created_at>=:start AND created_at<:end
        )
        SELECT module, count(*) AS quantity, false AS metered FROM entries GROUP BY module
        UNION ALL
        SELECT module, count, true FROM usage_counters WHERE org=:org AND period=:month""",
        start=start,
        end=end,
        month=period(start),
    )
    logged, counters = {}, {}
    for module, quantity, metered in rows:
        if metered:
            counters[module] = quantity
        else:
            name = METERED.get(module, module)
            logged[name] = logged.get(name, 0) + quantity
    logged["*"] = sum(logged.values())
    differences = {
        name: counters.get(name, 0) - logged.get(name, 0)
        for name in sorted(counters.keys() | logged.keys())
        if counters.get(name, 0) != logged.get(name, 0)
    }
    return {
        "period": period(start),
        "logged": logged,
        "metered": counters,
        "differences": differences,
    }
