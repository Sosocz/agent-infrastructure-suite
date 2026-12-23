"""T75: Pulse counts an outcome only when Verify confirms it now, for the declared scope.

The SQL oracle below reads Verify's own tables (labels and revocations) directly,
independently of the Pulse engine and of Pulse's revocation journal.
"""

import time
from hashlib import sha256
from uuid import uuid4

import pytest
from ais_client import APIError, Client
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.api.test_sdk_products import Bridge

COMMIT = "c0ffee1"
RULE = "7" * 64


def h(*parts):
    return sha256("/".join(map(str, parts)).encode()).hexdigest()


class World:
    """One organization: Verify manager and observer, Pulse manager and observer."""

    def __init__(self, transport=None, org=None, url="http://127.0.0.1"):
        from backend.core import issue

        self.org = org or uuid4().hex

        self.keys = {}

        def make(role, modules):
            kid, key = issue(self.org, role, modules)
            self.keys[(role, *modules)] = key
            if transport is None:
                return kid, Client(url, key)
            return kid, Client(url, key, transport=Bridge(transport))

        self.vobs_id, self.vobs = make("observer", ["verify"])
        _, self.vman = make("manager", ["verify"])
        self.pobs_id, self.pobs = make("observer", ["audit", "verify"])
        self.blind_id, self.blind = make("observer", ["audit"])
        _, self.pman = make("manager", ["audit"])
        self.runs = 0

    def mission(self, unit, status, *, commit=COMMIT, rule=RULE, finalize=True):
        """A Verify mission whose single open output is the test result for this unit."""
        self.runs += 1
        job = self.vman.verify.prepare(
            {
                "request_id": f"{unit}-{self.runs}",
                "observer": self.vobs_id,
                "revision": commit,
                "criterion_sha256": rule,
                "criteria_items": [unit],
            }
        )
        self.vobs.verify.observe(
            {
                "scope": job["scope"],
                "job_id": job["id"],
                "event_id": h("ev", job["id"]),
                "data": {"items": [{"item": unit, "status": status, "sha256": h(unit, self.runs)}]},
            }
        )
        if finalize:
            self.vman.verify.finalize(job["id"])
        return job["id"]

    def session(self, units, observer=None, request_id="s", **extra):
        spec = {
            "request_id": request_id,
            "model_revision": "m1",
            "capability": "tests-pass",
            "protocol_sha256": "a" * 64,
            "observer": observer or self.pobs_id,
            "target_ppm": 900000,
            "ttl_seconds": 3600,
            "items": dict.fromkeys(units, 1),
            "verify": {"revision": COMMIT, "criterion_sha256": RULE},
        } | extra
        return self.pman.pulse.register_session(spec)["id"]

    def observe(self, sid, unit, job, prev=0, client=None, event_id=None):
        return (client or self.pobs).pulse.record_verified_outcome(
            sid,
            {
                "event_id": event_id or h("p", unit, job),
                "item": unit,
                "previous_revision": prev,
                "verify_job": job,
            },
        )


@pytest.fixture
def world(db):
    from backend.main import app

    with TestClient(app) as transport:
        yield World(transport)


def reject(code, reason, fn, *args):
    with pytest.raises(APIError) as err:
        fn(*args)
    assert err.value.status == code, err.value
    assert reason in str(err.value), err.value


ORACLE = """
WITH s AS (
  SELECT body FROM resources WHERE org=:org AND kind='pulse_v1' AND id=:sid
), units AS (
  SELECT key AS unit FROM s, jsonb_each(s.body->'items')
), ev AS (
  SELECT e FROM s, jsonb_array_elements(s.body->'events') e
  WHERE coalesce(e->>'kind','arrival') <> 'revocation'
    AND (e->>'received_at_us')::bigint <= :t
), latest AS (
  SELECT DISTINCT ON (e->>'item') e->>'item' AS unit, e
  FROM ev ORDER BY e->>'item', (e->>'revision')::int DESC
), judged AS (
  SELECT u.unit,
    CASE
      WHEN l.e IS NULL THEN 'unknown'
      WHEN (l.e->>'expires_at_us')::bigint <= :t THEN 'unknown'
      WHEN EXISTS (
        SELECT 1 FROM resources r WHERE r.org=:org AND r.kind='certificate_revocation'
          AND r.id = l.e->>'verify_job'
          AND (extract(epoch FROM (r.body->>'at')::timestamptz)*1000000)::bigint <= :t
      ) THEN 'unknown'
      ELSE (SELECT j.body->'criteria_labels'->(l.e->>'item')->>1 FROM resources j
            WHERE j.org=:org AND j.kind='verify_job' AND j.id = l.e->>'verify_job')
    END AS state
  FROM units u LEFT JOIN latest l USING (unit)
)
SELECT count(*) AS n,
       count(*) FILTER (WHERE state='success') AS s,
       count(*) FILTER (WHERE state='failed') AS f
FROM judged
"""


def oracle(world, sid, t):
    from backend.core import engine

    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:o,true)"), {"o": world.org})
        n, s, f = conn.execute(text(ORACLE), {"org": world.org, "sid": sid, "t": t}).one()
    low, high = s, n - f
    required = -(-n * 900000 // 1_000_000)
    verdict = "met" if low >= required else "missed" if high < required else "indeterminate"
    return {"population": n, "success_min": low, "success_max": high, "cohort_target": verdict}


def view(status):
    keys = ("population", "success_min", "success_max", "cohort_target")
    return {k: status[k] for k in keys}


def pct(status):
    n = status["population"]
    return [100 * status["success_min"] // n, 100 * status["success_max"] // n]


def test_twenty_missions_revocation_then_failure(world):
    units = [f"u{i:02}" for i in range(20)]
    jobs = {u: world.mission(u, "success") for u in units[:11]}
    jobs[units[11]] = world.mission(units[11], "failed")
    sid = world.session(units)
    for unit, job in jobs.items():
        receipt = world.observe(sid, unit, job)
        assert receipt["kind"] == "arrival" and receipt["verified_at_us"] > 0
        assert receipt["outcome"] == ("failure" if unit == units[11] else "success")

    first = world.pman.pulse.capability_status(sid)
    assert pct(first) == [55, 95] and view(first) == oracle(world, sid, first["as_of_us"])
    assert first["counts"].get("pending", 0) + first["counts"].get("overdue", 0) == 8
    assert first["evidence"]["u00"]["valid_now"] is True

    world.vman.verify.revoke(jobs["u00"], "flaky-runner")
    second = world.pman.pulse.capability_status(sid)
    assert pct(second) == [50, 95] and view(second) == oracle(world, sid, second["as_of_us"])
    assert second["counts"]["revoked"] == 1 and "u00" in second["debt"]
    assert second["evidence"]["u00"]["valid_now"] is False
    assert second["evidence"]["u00"]["verified_at_us"] == first["evidence"]["u00"]["verified_at_us"]

    rerun = world.mission("u00", "failed")
    fix = world.observe(sid, "u00", rerun, prev=1)
    assert fix["kind"] == "correction" and fix["revision"] == 2
    third = world.pman.pulse.capability_status(sid)
    assert pct(third) == [50, 90] and view(third) == oracle(world, sid, third["as_of_us"])

    kinds = [e["kind"] for e in world.pman.pulse.capability_history(sid)["events"]]
    assert kinds.count("arrival") == 12 and kinds.count("correction") == 1
    assert kinds.count("revocation") == 1 and kinds.index("revocation") < kinds.index("correction")

    # The historical view never uses evidence that was not available yet.
    before = world.pman.pulse.capability_status(sid, as_of_us=first["as_of_us"])
    assert pct(before) == [55, 95] and view(before) == oracle(world, sid, first["as_of_us"])
    genesis = world.pman.pulse.capability_status(sid, as_of_us=first["registered_at_us"])
    assert pct(genesis) == [0, 100]


def test_certificate_validity_is_not_success_and_refusal_is_not_failure(world):
    good, bad = world.mission("a", "success"), world.mission("b", "failed")
    sid = world.session(["a", "b", "c"])
    assert world.observe(sid, "b", bad)["outcome"] == "failure"  # sealed, current, but failed
    # A declared outcome that contradicts Verify is refused.
    payload = {"event_id": "lie", "item": "a", "previous_revision": 0, "verify_job": good}
    reject(
        409,
        "outcome_mismatch",
        world.pobs.pulse.record_verified_outcome,
        sid,
        payload | {"outcome": "failure"},
    )
    # The observer cannot read Verify: unavailable, never a failure.
    blind = world.session(["a"], observer=world.blind_id, request_id="blind")
    reject(403, "verify_unavailable", world.observe, blind, "a", good, 0, world.blind)
    status = world.pman.pulse.capability_status(blind)
    assert status["counts"] == {"pending": 1} or status["counts"] == {"overdue": 1}
    assert [status["success_min"], status["success_max"]] == [0, 1]


def test_scope_commit_rule_open_duplicate_and_expiry(world, db):
    from backend.main import app

    sid = world.session(["a", "b"])
    with TestClient(app) as transport:
        stranger = World(transport)
        foreign = stranger.mission("a", "success")
    reject(422, "evidence_not_found", world.observe, sid, "a", foreign)
    reject(
        422,
        "revision_mismatch",
        world.observe,
        sid,
        "a",
        world.mission("a", "success", commit="bad"),
    )
    reject(
        422, "rule_mismatch", world.observe, sid, "a", world.mission("a", "success", rule="8" * 64)
    )
    reject(
        409, "verify_open", world.observe, sid, "a", world.mission("a", "success", finalize=False)
    )
    other = world.mission("b", "success")
    reject(422, "item_mismatch", world.observe, sid, "a", other)
    revoked = world.mission("a", "success")
    world.vman.verify.revoke(revoked, "bad")
    reject(409, "evidence_revoked", world.observe, sid, "a", revoked)

    ok = world.mission("a", "success")
    first = world.observe(sid, "a", ok)
    assert world.observe(sid, "a", ok) == first  # exact retry: same receipt
    reject(409, "reused_evidence", world.observe, sid, "a", ok, 1, None, "again")
    assert world.pman.pulse.capability_status(sid)["success_min"] == 1

    short = world.session(["a"], request_id="short", ttl_seconds=1)
    receipt = world.observe(short, "a", world.mission("a", "success"))
    time.sleep(1.05)
    assert world.pman.pulse.capability_status(short)["counts"] == {"expired": 1}
    later = world.pman.pulse.capability_status(short, as_of_us=receipt["expires_at_us"])
    assert later["counts"] == {"expired": 1} and later["success_min"] == 0
    assert (
        world.pman.pulse.capability_status(short, as_of_us=receipt["received_at_us"])["success_min"]
        == 1
    )


def test_legacy_sessions_unchanged(world):
    spec = {
        "request_id": "legacy",
        "model_revision": "m1",
        "capability": "c",
        "protocol_sha256": "a" * 64,
        "observer": world.pobs_id,
        "target_ppm": 500000,
        "ttl_seconds": 60,
        "items": {"x": None},
    }
    sid = world.pman.pulse.register_session(spec)["id"]
    assert world.pman.pulse.register_session(spec)["id"] == sid
    world.pobs.pulse.record_verified_outcome(
        sid,
        {
            "event_id": "e",
            "item": "x",
            "previous_revision": 0,
            "outcome": "success",
            "evidence_sha256": "b" * 64,
        },
    )
    reject(422, "verify_session", world.observe, sid, "x", world.mission("x", "success"))
    status = world.pman.pulse.capability_status(sid)
    assert status["success_min"] == 1 and "evidence" not in status
    history = world.pman.pulse.capability_history(sid)
    assert not {"verify", "strata"} & history["session"].keys()
    assert history["session"]["items"] == {"x": None}
    # Response shape of T74 receipts is unchanged: no new null fields.
    assert set(history["events"][0]) == {
        "event_id",
        "item",
        "previous_revision",
        "outcome",
        "evidence_sha256",
        "seq",
        "revision",
        "received_at_us",
        "expires_at_us",
    }


def test_evidence_reuse_across_sessions_with_shared_revocation(world):
    """Concept 09 within one organization: one Verify acquisition serves two measurements.

    Re-acquiring per consumer would need one Verify mission per unit and session. A
    revocation in Verify removes the evidence from both at once.
    """
    units = ["a", "b", "c"]
    jobs = {u: world.mission(u, "success") for u in units}
    created = world.runs
    strict = world.session(units, request_id="strict", target_ppm=1_000_000)
    loose = world.session(units, request_id="loose", target_ppm=500_000)
    for sid in (strict, loose):
        for u in units:
            world.observe(sid, u, jobs[u])
    assert world.runs == created == 3  # 3 acquisitions instead of 6
    assert world.pman.pulse.capability_status(strict)["cohort_target"] == "met"
    world.vman.verify.revoke(jobs["a"], "bad")
    assert world.pman.pulse.capability_status(strict)["cohort_target"] == "indeterminate"
    assert world.pman.pulse.capability_status(loose)["counts"]["revoked"] == 1
