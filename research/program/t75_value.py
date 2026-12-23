"""T75 value benchmark: AIS Pulse vs an ordinary client keeping its own SQL registry.

Same scenario, same reports, same Verify missions. No model call. Three consumers:

- naive_sql: stores each report in SQLite and trusts the declared outcome (latest per unit).
- diligent_sql: same registry, but re-reads every referenced Verify mission at each read
  and applies the same admission rules as Pulse (sealed, commit, rule, item, revocation).
- ais: one Pulse status call.

Run (PostgreSQL test database required):
    python -m research.program.t75_value > research/program/results/t75-value.json
"""

import inspect
import json
import os
import sqlite3
import time
from hashlib import sha256

COMMIT, RULE = "c0ffee1", "7" * 64


class Counter:
    """Wraps an SDK client to count calls made by one consumer."""

    def __init__(self, client):
        self.client, self.calls = client, 0

    def status(self, job):
        self.calls += 1
        return self.client.verify.status(job)


class NaiveSQL:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute(
            "CREATE TABLE r(seq INTEGER PRIMARY KEY, unit TEXT, outcome TEXT, job TEXT)"
        )

    def ingest(self, unit, outcome, job):
        self.db.execute("INSERT INTO r(unit,outcome,job) VALUES (?,?,?)", (unit, outcome, job))

    def latest(self):
        return self.db.execute(
            "SELECT unit,outcome,job FROM r WHERE seq IN (SELECT max(seq) FROM r GROUP BY unit)"
        ).fetchall()

    def successes(self):
        return {u for u, o, _ in self.latest() if o == "success"}


class DiligentSQL(NaiveSQL):
    def __init__(self, verify):
        super().__init__()
        self.verify = verify

    def successes(self):
        confirmed = set()
        for unit, _, job in self.latest():
            st = self.verify.status(job)
            if (
                st["revocation"] is None
                and st["closed_at"] is not None
                and st["snapshot"]
                and st["checks"].get("replay") is True
                and st["scope"]["revision"] == COMMIT
                and st["scope"]["rule_version"] == RULE
                and st["coverage"]["validated"] >= 1
                and unit not in st["coverage"]["failed_items"]
                and unit not in st["coverage"]["missing"]
            ):
                confirmed.add(unit)
        return confirmed


def ais_successes(pman, sid):
    status = pman.pulse.capability_status(sid)
    return {
        u
        for u, e in (status.get("evidence") or {}).items()
        if e["valid_now"] and e["outcome"] == "success"
    }


def truth(world, jobs_now):
    """Units whose current Verify mission confirms success for this commit and rule."""
    confirmed = set()
    for unit, job in jobs_now.items():
        st = world.vman.verify.status(job)
        if (
            st["revocation"] is None
            and st["closed_at"]
            and st["scope"]["revision"] == COMMIT
            and st["scope"]["rule_version"] == RULE
            and unit not in st["coverage"]["failed_items"]
            and st["coverage"]["validated"] >= 1
        ):
            confirmed.add(unit)
    return confirmed


def lines(obj):
    src = inspect.getsource(obj)
    return sum(
        1 for line in src.splitlines() if line.strip() and not line.strip().startswith(("#", '"""'))
    )


def run(world):
    from ais_client import APIError

    units = [f"u{i:02}" for i in range(20)]
    reports = []  # (unit, declared outcome, verify job) as a CI reporter would send them
    jobs = {}
    for u in units[:11]:
        jobs[u] = world.mission(u, "success")
        reports.append((u, "success", jobs[u]))
    jobs["u11"] = world.mission("u11", "failed")
    reports.append(("u11", "failure", jobs["u11"]))
    # Faulty reports, as seen in real pipelines.
    reports.append(("u12", "success", world.mission("u12", "failed")))  # wrong claim
    reports.append(
        ("u13", "success", world.mission("u13", "success", commit="other"))
    )  # stale commit
    reports.append(
        ("u14", "success", world.mission("u14", "success", finalize=False))
    )  # not sealed
    reports.append(("u00", "success", jobs["u00"]))  # duplicate delivery

    sid = world.session(units)
    counter = Counter(world.vman)
    naive, diligent = NaiveSQL(), DiligentSQL(counter)
    revisions = {}
    admitted = {}
    rejected = {}
    for n, (unit, outcome, job) in enumerate(reports):
        naive.ingest(unit, outcome, job)
        diligent.ingest(unit, outcome, job)
        try:
            world.pobs.pulse.record_verified_outcome(
                sid,
                {
                    "event_id": f"r{n}",
                    "item": unit,
                    "previous_revision": revisions.get(unit, 0),
                    "verify_job": job,
                    "outcome": outcome,
                },
            )
            revisions[unit] = revisions.get(unit, 0) + 1
            admitted[unit] = job
        except APIError as exc:
            rejected[f"r{n}:{unit}"] = exc.code

    checkpoints = {}

    def measure(name):
        before = counter.calls
        t0 = time.perf_counter()
        d = diligent.successes()
        t_d = time.perf_counter() - t0
        t0 = time.perf_counter()
        a = ais_successes(world.pman, sid)
        t_a = time.perf_counter() - t0
        n = naive.successes()
        real = truth(world, admitted)
        checkpoints[name] = {
            "true_successes": len(real),
            "false_successes": {
                "naive_sql": len(n - real),
                "diligent_sql": len(d - real),
                "ais": len(a - real),
            },
            "missed_successes": {
                "naive_sql": len(real - n),
                "diligent_sql": len(real - d),
                "ais": len(real - a),
            },
            "consumer_calls_to_verify": {
                "naive_sql": 0,
                "diligent_sql": counter.calls - before,
                "ais": 0,
            },
            "consumer_calls_total": {
                "naive_sql": 0,
                "diligent_sql": counter.calls - before,
                "ais": 1,
            },
            "local_read_ms": {"diligent_sql": round(t_d * 1000, 1), "ais": round(t_a * 1000, 1)},
        }

    measure("after_ingest")
    world.vman.verify.revoke(jobs["u01"], "runner-compromised")
    measure("after_revocation")
    rerun = world.mission("u01", "failed")
    naive.ingest("u01", "failure", rerun)
    diligent.ingest("u01", "failure", rerun)
    world.pobs.pulse.record_verified_outcome(
        sid,
        {
            "event_id": "fix",
            "item": "u01",
            "previous_revision": revisions["u01"],
            "verify_job": rerun,
        },
    )
    admitted["u01"] = rerun
    measure("after_correction")
    return {
        "scenario": {"units": 20, "reports": len(reports), "faulty_reports": 4, "revocations": 1},
        "pulse_rejections": rejected,
        "checkpoints": checkpoints,
        "correction_reflected_on_first_read_after_revocation": {
            k: checkpoints["after_revocation"]["false_successes"][k] == 0
            for k in ("naive_sql", "diligent_sql", "ais")
        },
        "second_consumer_code_lines": {
            "naive_sql": lines(NaiveSQL),
            "diligent_sql": lines(NaiveSQL) + lines(DiligentSQL),
            "ais": lines(ais_successes),
        },
        "second_consumer_needs_verify_key": {
            "naive_sql": False,
            "diligent_sql": True,
            "ais": False,
        },
        "limits": [
            "Local in-process ASGI transport; timings are not network latencies.",
            (
                "Diligent baseline reuses AIS's own Verify status API; a client without it "
                "would need its own verification service."
            ),
            (
                "Pulse performs one Verify read per admission server-side; this cost is not "
                "shown as consumer calls."
            ),
        ],
    }


def main():
    from fastapi.testclient import TestClient

    os.environ.setdefault("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")
    from backend.main import app
    from tests.api.test_t75_pulse_verify import World

    with TestClient(app) as transport:
        result = run(World(transport))
    result["sha256_of_benchmark_source"] = sha256(inspect.getsource(run).encode()).hexdigest()
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
