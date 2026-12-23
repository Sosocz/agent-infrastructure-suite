"""Read-only, repeatable replay of all sealed test receipts, without exporting identifiers."""

import json
import os
from collections import Counter, defaultdict

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import make_url


def main():
    url = os.environ["TEST_DATABASE_URL"]
    if not (make_url(url).database or "").endswith("_test"):
        raise ValueError("Dedicated test DB required")
    os.environ["DATABASE_URL"] = url
    from backend import missions
    from backend.core import Context, engine, modules_available

    if engine.url != make_url(url):
        raise ValueError("Unexpected database")
    summary = defaultdict(Counter)
    with engine.connect() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        orgs = conn.execute(text("SELECT id FROM organizations")).scalars().all()
        for org in orgs:
            ctx = Context(conn, org, "receipt-check", "manager", sorted(modules_available))
            ctx.sql("SELECT set_config('suite.org', :org, true)")
            sealed = ctx.sql(
                """SELECT id, kind, body->'seal'->>'rules_version' FROM resources
                WHERE org=:org AND kind IN ('job','verify_job','audit_job') AND body ? 'seal'"""
            ).all()
            for job, kind, version in sealed:
                ctx.job_kind = kind
                counts = summary[version or "unknown"]
                counts["sealed"] += 1
                try:
                    result = missions.replay(job, ctx)
                except HTTPException as error:
                    counts[f"unavailable_{error.status_code}"] += 1
                    continue
                for flag in ("snapshot_matches", "decision_matches", "digest_matches", "matches"):
                    counts[flag] += int(result[flag])
        conn.rollback()
    print(json.dumps(summary, indent=2, sort_keys=True))
    return int(any(row["sealed"] != row["matches"] for row in summary.values()))


if __name__ == "__main__":
    raise SystemExit(main())
