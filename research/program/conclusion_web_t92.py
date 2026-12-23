"""Cost of applying one source correction to a growing web of conclusions, over HTTP.

Protocol, fixed before the first run. Conclusions form chains of five over 40 facts. One fact
changes, the service refreshes, and a reference evaluates every conclusion from the stored rules.
- H1: after every correction, stored verdicts equal the full recomputation.
- H2: a refresh evaluates only dependents of the change: a fixed share here, 1/40 of the web.
- H3: with 1200 conclusions, a refresh over HTTP is faster than reading every rule from the
  database and recomputing in process. The comparison favours the reference: no HTTP, no journal.
- Early cutoff: a renewal with unchanged content evaluates direct dependents and stops there.

Run: PYTHONPATH=sdk/python TEST_DATABASE_URL=... python -m research.program.conclusion_web_t92 [out]
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

from ais_client import Client
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from backend.engines import conclusions as engine
from demos.loopback import local_server

FACTS, SIZES, ROUNDS = 40, (200, 600, 1200), 12
D = "a" * 64


def stored(conn, org, web):
    """Read every fact and rule, as a service without an index would have to."""
    conn.execute(text("SELECT set_config('suite.org',:o,true)"), {"o": org})
    where = " WHERE org=:o AND web=:w"
    keys = {"o": org, "w": web}
    facts = {
        f"f {r.feed} {r.fact}": {"state": r.state, "version": r.version}
        for r in conn.execute(text("SELECT feed,fact,state,version FROM web_facts" + where), keys)
    }
    branches = {
        (r.claim, r.branch): engine.Rule.model_validate(r.body)
        for r in conn.execute(text("SELECT claim,branch,body FROM web_branches" + where), keys)
    }
    claims = dict(
        conn.execute(text("SELECT claim,status FROM web_claims" + where), keys).tuples().all()
    )
    return facts, branches, claims


def reference(db, org, web, recompute):
    start = perf_counter()
    with db.begin() as conn:
        facts, branches, claims = stored(conn, org, web)
    _, verdicts = recompute(facts, branches)
    seconds = perf_counter() - start
    same = claims == {k: v["status"] for k, v in verdicts.items()}
    return seconds, same


def scenario(base, db, issue, size):
    org = uuid4().hex
    observer_id, observer_key = issue(org, "observer", ("audit",))
    manager = Client(base, issue(org, "manager", ("audit",))[1], timeout=60)
    observer = Client(base, observer_key, timeout=60)
    feed = manager.signal.register_feed({"request_id": "f", "publisher": observer_id})["id"]
    versions = {}

    def say(i, version, present=True):
        observer.signal.publish(
            feed,
            {
                "event_id": uuid4().hex,
                "fact": f"f{i}",
                "previous_version": versions.get(i),
                "version": version,
                "observed_at": datetime.now(UTC).isoformat(),
                "ttl_seconds": 86400,
                "present": present,
                "coverage_complete": not present,
            },
        )
        versions[i] = version

    for i in range(FACTS):
        say(i, "aa.0")
    web = manager.web.create("w", [feed])["id"]
    for n in range(size):
        premise = {"kind": "fact", "feed": feed, "fact": f"f{n % FACTS}", "match": "any"}
        if n >= FACTS and (n // FACTS) % 5:
            premise = {"kind": "claim", "claim": f"c{n - FACTS}"}
        manager.web.publish(
            web,
            {
                "request_id": f"r{n}",
                "claim": f"c{n}",
                "statement_sha256": D,
                "supports": [[premise]],
            },
        )
    refreshes, full, evaluated, renewals, same = [], [], [], [], True
    for r in range(ROUNDS):
        fact, change = r % FACTS, r % 2 == 0
        say(fact, f"aa.{r + 1}", present=not change)
        start = perf_counter()
        report = manager.web.refresh(web)
        elapsed = perf_counter() - start
        (evaluated if change else renewals).append(report["evaluated"])
        if change:
            refreshes.append(elapsed)
        seconds, equal = reference(db, org, web, engine.recompute)
        full.append(seconds)
        same &= equal
    for c in (manager, observer):
        c._http.close()
    return {
        "conclusions": size,
        "refresh_http_ms_p50": round(1000 * median(refreshes), 1),
        "full_recomputation_ms_p50": round(1000 * median(full), 1),
        "evaluated_after_a_change": sorted(set(evaluated)),
        "evaluated_after_a_renewal": sorted(set(renewals)),
        "equal_to_reference": same,
    }


def main():
    with local_server() as base:
        command.upgrade(Config("alembic.ini"), "head")
        from backend.core import engine as db
        from backend.core import issue

        rows = [scenario(base, db, issue, s) for s in SIZES]
    last = rows[-1]
    return {
        "lot": "T92",
        "kind": "loopback_synthetic_graph",
        "rounds": ROUNDS,
        "verdicts": {
            "H1_equal_to_full_recomputation": all(r["equal_to_reference"] for r in rows),
            "H2_only_dependents_evaluated": all(
                max(r["evaluated_after_a_change"]) <= r["conclusions"] / FACTS for r in rows
            ),
            "H3_faster_than_reading_everything": last["refresh_http_ms_p50"]
            < last["full_recomputation_ms_p50"],
        },
        "sizes": rows,
    }


if __name__ == "__main__":
    out = json.dumps(main(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(out + "\n", encoding="utf-8", newline="\n")
    print(out)
