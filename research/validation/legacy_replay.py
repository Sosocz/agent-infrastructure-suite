"""Backward compatibility on real data: replay every sealed mission stored in the test database.

The missions were sealed by earlier versions of the code (policies 1, 2 and 3, engines 1.0.0 and
1.1.0) during the previous end-to-end runs. Each replay runs inside a transaction that is rolled
back, with the tenant set through the same `suite.org` setting as the API. Prints no secret.
    .venv/Scripts/python research/validation/legacy_replay.py
"""

import json
import os
import pathlib
import sys
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
url_file = ROOT / ".local" / "url"
os.environ.setdefault("DATABASE_URL", url_file.read_text().strip() if url_file.exists() else "")
if not os.environ["DATABASE_URL"].rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise SystemExit("dedicated _test database required")

from fastapi import HTTPException
from sqlalchemy import text

from backend import history, missions
from backend.core import Context, engine, modules_available


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with engine.connect() as conn:
        orgs = [r[0] for r in conn.execute(text("SELECT id FROM organizations ORDER BY id"))]
    tally, failures = Counter(), []
    for org in orgs:
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": org})
                ctx = Context(conn, org, "legacy-replay", "manager", sorted(modules_available))
                rows = conn.execute(
                    text("SELECT id, body FROM resources WHERE org=:org AND kind='job'"),
                    {"org": org},
                )
                for job_id, body in rows.all():
                    if "seal" not in body:
                        tally["open_or_unsealed"] += 1
                        continue
                    label = f"policy{body.get('policy', 1)}|{history.version(body)}"
                    try:
                        result = missions.replay(job_id, ctx)
                        ok = result["matches"]
                        kind = (
                            "match"
                            if ok
                            else (
                                "digest_only"
                                if result["snapshot_matches"] and result["decision_matches"]
                                else "DECISION_OR_SNAPSHOT"
                            )
                        )
                    except HTTPException as exc:
                        ok, kind = False, f"http_{exc.status_code}:{exc.detail}"
                    tally[(label, kind)] += 1
                    if ok is not True:
                        failures.append(
                            {
                                "org_prefix": org[:14],
                                "job": job_id[:8],
                                "label": label,
                                "closed_at": body["closed_at"],
                                "kind": kind,
                            }
                        )
            finally:
                tx.rollback()
    out = {
        "organizations": len(orgs),
        "sealed_by_version": {
            f"{k[0]} -> {k[1]}": v for k, v in tally.items() if isinstance(k, tuple)
        },
        "unsealed": tally["open_or_unsealed"],
        "non_matching": failures[:20],
        "non_matching_count": len(failures),
    }
    print(json.dumps(out, indent=1, ensure_ascii=False))
    pathlib.Path(__file__).with_name("legacy_replay.json").write_text(
        json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
