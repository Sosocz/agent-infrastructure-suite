"""Test-only exact escrow quota benchmark. No production billing changes.

Each tenant/period has a fixed quota split across 16 PostgreSQL rows. A request
can spend any remaining slot. Both per-product and total counts are committed
with the Flow operation. Exhaustion fallback releases any speculative locks
before waiting in deterministic order.
"""

import argparse
import json
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi import HTTPException
from sqlalchemy import text

from demos.loopback import local_server, test_database
from scripts.bench_flow_v2 import request, workload

TABLE = "usage_counters_c3_escrow_v1"
STRIPES = 16


class NoSlot(Exception):
    pass


def install(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
          org text NOT NULL, period text NOT NULL, stripe int NOT NULL,
          capacity bigint NOT NULL CHECK (capacity >= 0),
          used bigint NOT NULL DEFAULT 0 CHECK (used >= 0 AND used <= capacity),
          modules jsonb NOT NULL DEFAULT '{{}}',
          PRIMARY KEY (org, period, stripe)
        )""")
        conn.exec_driver_sql(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
        conn.exec_driver_sql(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY")
        exists = conn.execute(
            text("SELECT 1 FROM pg_policies WHERE tablename=:t AND policyname='c3_tenant'"),
            {"t": TABLE},
        ).first()
        if not exists:
            conn.exec_driver_sql(f"""CREATE POLICY c3_tenant ON {TABLE}
              USING (org=current_setting('suite.org',true))
              WITH CHECK (org=current_setting('suite.org',true))""")


def seed(engine, org, period, quota):
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        conn.execute(
            text(f"""INSERT INTO {TABLE}(org,period,stripe,capacity)
            SELECT :org,:period,s,:quota / :n + CASE WHEN s < :quota % :n THEN 1 ELSE 0 END
            FROM generate_series(0,:n-1) AS s"""),
            {"org": org, "period": period, "quota": quota, "n": STRIPES},
        )


def snapshot(engine, org, period):
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        rows = conn.execute(
            text(f"SELECT capacity,used,modules FROM {TABLE} WHERE org=:org AND period=:p"),
            {"org": org, "p": period},
        ).all()
    assert len(rows) == STRIPES
    counts = {}
    for capacity, used, modules in rows:
        assert 0 <= used <= capacity
        assert sum(modules.values()) == used
        for module, count in modules.items():
            counts[module] = counts.get(module, 0) + count
    return {
        "capacity": sum(r.capacity for r in rows),
        "used": sum(r.used for r in rows),
        "modules": counts,
    }


def spend(ctx, period, module):
    # Randomize the starting stripe even when every operation uses the same API key.
    # The fallback uses a single ordered blocking selection. A failed speculative
    # selection is rolled back to its savepoint before acquiring blocking locks.
    def choose(wait):
        order = "stripe" if wait else "(stripe - :start + :n) % :n"
        locking = "FOR UPDATE" if wait else "FOR UPDATE SKIP LOCKED"
        return ctx.sql(
            f"""WITH chosen AS (
              SELECT stripe FROM {TABLE}
              WHERE org=:org AND period=:p AND used<capacity
              ORDER BY {order} LIMIT 1 {locking}
            )
            UPDATE {TABLE} AS q SET used=q.used+1,
              modules=jsonb_set(q.modules, ARRAY[cast(:m AS text)],
                 to_jsonb(coalesce((q.modules->>:m)::bigint,0)+1),true)
            FROM chosen
            WHERE q.org=:org AND q.period=:p AND q.stripe=chosen.stripe
            RETURNING q.used""",
            p=period,
            m=module,
            start=secrets.randbelow(STRIPES),
            n=STRIPES,
        ).scalar_one_or_none()

    try:
        with ctx.conn.begin_nested():
            if choose(False) is None:
                raise NoSlot()
    except NoSlot:
        if choose(True) is None:
            raise HTTPException(429, "quota_exceeded")


def candidate_meter(ctx, module):
    from backend import billing, credits

    name, limits = billing._limits(ctx, module)
    if not limits["hard_limit"] or limits["requests_per_month"] is None:
        raise RuntimeError("Prototype requires a fixed hard quota")
    clock = ctx.sql("SELECT clock_timestamp()").scalar_one()
    spend(ctx, billing.period(clock.astimezone(UTC)), name)
    charge = credits.cost(limits, name)
    if charge:
        credits.change(ctx, -charge, name, ctx.source)
    return clock


def candidate_precheck(ctx, module, *, defer_quota=False):
    from backend import billing

    _, limits = billing._limits(ctx, module)
    ctx.grants = sorted(set(ctx.grants).intersection(limits["modules"]))
    if module in billing.METERED and not {"contracts", "coverage", "economics"}.intersection(
        ctx.grants
    ):
        raise HTTPException(403, "module_not_in_plan")
    quota = limits["requests_per_month"]
    if defer_quota:
        return
    period = billing.period(ctx.sql("SELECT clock_timestamp()").scalar_one().astimezone(UTC))
    used = ctx.sql(
        f"SELECT coalesce(sum(used),0) FROM {TABLE} WHERE org=:org AND period=:p", p=period
    ).scalar_one()
    if used >= quota:
        raise HTTPException(429, "quota_exceeded")


def exhaustion(base, engine, issue, revoke, period):
    """Force capacity races and a rolled-back charge through the real Flow endpoint."""
    from backend import billing

    quota = 17
    org = uuid4().hex
    kid, secret = issue(org, "manager", ["sync"])
    seed(engine, org, period, quota)
    original = billing.meter
    plan = billing.DEFAULT_PLANS["free"]
    previous_quota = plan["requests_per_month"]
    plan["requests_per_month"] = quota
    try:
        with httpx.Client(base_url=base + "/v1/", timeout=60, trust_env=False) as client:
            tree = request(
                client,
                secret,
                "POST",
                "sync/flows",
                {
                    "request_id": "root",
                    "flow": "root",
                    "rights": ["compute"],
                    "budget": 100,
                    "deadline": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                },
            ).json()["tree"]
            path = f"sync/flows/{tree}/ops"
            body = {
                "op": "effect",
                "flow": "root",
                "epoch": 1,
                "key": "rollback",
                "right": "compute",
                "cost": 1,
                "payload_sha256": "a" * 64,
            }

            def rollback(ctx, module):
                original(ctx, module)
                raise HTTPException(503, "injected_after_meter")

            billing.meter = rollback
            try:
                got = client.post(path, json=body, headers={"X-API-Key": secret})
                assert got.status_code == 503
            finally:
                billing.meter = original
            assert snapshot(engine, org, period)["used"] == 1

            def attempt(n):
                # Individual clients in the pool are independent HTTP callers.
                with httpx.Client(base_url=base + "/v1/", timeout=60, trust_env=False) as caller:
                    payload = body | {"key": f"e-{n}"}
                    response = caller.post(path, json=payload, headers={"X-API-Key": secret})
                    return response.status_code, payload

            with ThreadPoolExecutor(32) as pool:
                results = list(pool.map(attempt, range(32)))
            accepted = [p for status, p in results if status == 200]
            assert len(accepted) == quota - 1
            assert all(status in (200, 429) for status, _ in results)
            replay = client.post(path, json=accepted[0], headers={"X-API-Key": secret})
            assert replay.status_code == 200
            assert snapshot(engine, org, period) == {
                "capacity": quota,
                "used": quota,
                "modules": {"sync": quota},
            }
        with engine.begin() as conn:
            conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
            effects = conn.execute(
                text("SELECT count(*) FROM resources WHERE org=:org AND kind='flow_effect_v2'"),
                {"org": org},
            ).scalar_one()
            spent = conn.execute(
                text(
                    "SELECT (body->>'spent')::int FROM resources WHERE org=:org AND kind='flow_node_v2'"
                ),
                {"org": org},
            ).scalar_one()
            assert effects == spent == quota - 1
            conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": uuid4().hex})
            assert (
                conn.execute(
                    text(f"SELECT count(*) FROM {TABLE} WHERE org=:org"), {"org": org}
                ).scalar_one()
                == 0
            )
        return {
            "capacity": quota,
            "attempted_effects": len(results),
            "accepted_effects": len(accepted),
            "refused": len(results) - len(accepted),
            "rollback_preserved": True,
            "replay_at_capacity": True,
            "rls_verified": True,
        }
    finally:
        plan["requests_per_month"] = previous_quota
        revoke(kid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--operations", type=int, default=200)
    args = parser.parse_args()
    if not 32 <= args.operations <= 2000:
        parser.error("operations 32..2000")
    test_database()
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")
    from backend import billing
    from backend.core import engine, issue, revoke

    if os.getenv("AIS_PLANS_FILE"):
        raise ValueError("Prototype requires the unmodified local default plan")
    install(engine)
    period = billing.period()
    quota = billing.DEFAULT_PLANS["free"]["requests_per_month"]
    old_meter, old_precheck = billing.meter, billing.precheck
    cases = []
    with local_server() as base:
        try:
            for mode in ("original", "escrow", "escrow", "original"):
                orgs = set()

                def provision(org, role, modules, orgs=orgs, mode=mode):
                    key = issue(org, role, modules)
                    if org not in orgs:
                        orgs.add(org)
                        if mode == "escrow":
                            seed(engine, org, period, quota)
                    return key

                billing.meter = candidate_meter if mode == "escrow" else old_meter
                billing.precheck = candidate_precheck if mode == "escrow" else old_precheck
                for workers in (1, 8, 16, 32):
                    orgs.clear()
                    result = workload(
                        base,
                        engine,
                        provision,
                        revoke,
                        flows=8,
                        trees=8,
                        concurrency=workers,
                        mode="distinct",
                        operations=args.operations,
                    )
                    if mode == "escrow":
                        counts = snapshot(engine, orgs.pop(), period)
                        assert counts["used"] == args.operations + 8 * 8 + 8
                        assert counts["modules"] == {"sync": counts["used"]}
                        result["usage_verified"] = counts
                    result["meter"] = mode
                    cases.append(result)
                    print(
                        mode,
                        workers,
                        round(result["active_throughput_ops_s"], 2),
                        result["latency_ms"],
                        flush=True,
                    )
            billing.meter, billing.precheck = candidate_meter, candidate_precheck
            boundary = exhaustion(base, engine, issue, revoke, period)
        finally:
            billing.meter, billing.precheck = old_meter, old_precheck
    report = {
        "scope": "test-only fixed hard quota per new tenant/period, 16 escrow slots, "
        "actual REST+PG workload, ABBA; no plan transitions or old counter migration",
        "external_spend": 0,
        "cases": cases,
        "exhaustion": boundary,
    }
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)


if __name__ == "__main__":
    main()
