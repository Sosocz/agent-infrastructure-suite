"""T76-C2/C3: Pulse and Signal under the Audit meter, credits and quota, and tenant isolation.

A refused, failed or replayed request is never counted or charged. A request refused by the
quota or the wallet leaves no trace in the product state. Another organization sees nothing.
"""

import json
from uuid import uuid4

import pytest
from ais_client import APIError, Client
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.api.test_sdk_products import Bridge
from tests.api.test_t75_pulse_verify import World
from tests.api.test_t75_signal import fact


@pytest.fixture
def plans(tmp_path, monkeypatch):
    from backend import billing

    def apply(**free):
        catalog = json.loads(json.dumps(billing.DEFAULT_PLANS))
        catalog["free"].update(free)
        path = tmp_path / f"plans-{uuid4().hex}.json"
        path.write_text(json.dumps(catalog), encoding="utf-8")
        monkeypatch.setenv("AIS_PLANS_FILE", str(path))

    return apply


@pytest.fixture
def transport(db):
    from backend.main import app

    with TestClient(app) as client:
        yield client


def tenant(transport, org=None):
    from backend.core import issue

    org = org or uuid4().hex

    def make(role, modules=("audit",)):
        kid, key = issue(org, role, list(modules))
        return kid, Client("http://127.0.0.1", key, transport=Bridge(transport))

    return org, make


def as_org(db, org, sql, **params):
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        return conn.execute(text(sql), {"org": org, **params}).all()


def audit_count(db, org):
    rows = as_org(db, org, "SELECT count FROM usage_counters WHERE org=:org AND module='audit'")
    return rows[0][0] if rows else 0


def feed_events(db, org, feed):
    rows = as_org(db, org, "SELECT body FROM resources WHERE org=:org AND id=:id", id=feed)
    return rows[0][0]["head"] if rows else None


def reject(status, code, fn, *args):
    with pytest.raises(APIError) as err:
        fn(*args)
    assert (err.value.status, err.value.code) == (status, code), err.value


def test_signal_counts_successes_only(db, transport, plans):
    plans()
    org, make = tenant(transport)
    _, owner = make("manager")
    pub_id, pub = make("observer")
    feed = owner.signal.register_feed({"request_id": "f", "publisher": pub_id})["id"]
    owner.signal.register_feed({"request_id": "f", "publisher": pub_id})  # idempotent replay
    event = fact("e1", "stock", "v1", True)
    first = pub.signal.publish(feed, event)
    assert pub.signal.publish(feed, event) == first  # exact replay
    reject(409, "stale_version", pub.signal.publish, feed, fact("e2", "stock", "v2", True))
    owner.signal.changes(feed)
    # register + publish + changes; the replays and the refusal are free.
    assert audit_count(db, org) == 3
    assert feed_events(db, org, feed) == 1


def test_quota_refusal_leaves_no_event(db, transport, plans):
    plans(requests_per_month=3)
    org, make = tenant(transport)
    _, owner = make("manager")
    pub_id, pub = make("observer")
    feed = owner.signal.register_feed({"request_id": "f", "publisher": pub_id})["id"]
    pub.signal.publish(feed, fact("e1", "stock", "v1", True))
    pub.signal.publish(feed, fact("e2", "recall", "v1", False, complete=True))
    reject(429, "quota_exceeded", pub.signal.publish, feed, fact("e3", "stock", "v2", True, "v1"))
    reject(429, "quota_exceeded", owner.signal.changes, feed)
    assert feed_events(db, org, feed) == 2
    assert audit_count(db, org) == 3


def test_credits_charge_once_and_refusal_rolls_back(db, transport, plans):
    plans(credit_costs={"audit": 3})
    org, make = tenant(transport)
    _, owner = make("manager")
    pub_id, pub = make("observer")
    reject(
        402,
        "insufficient_credits",
        owner.signal.register_feed,
        {"request_id": "f", "publisher": pub_id},
    )
    assert as_org(db, org, "SELECT count(*) FROM resources WHERE org=:org")[0][0] == 0
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        conn.execute(
            text("INSERT INTO billing_wallets(org,balance,granted) VALUES(:org,7,7)"),
            {"org": org},
        )
    feed = owner.signal.register_feed({"request_id": "f", "publisher": pub_id})["id"]
    owner.signal.register_feed({"request_id": "f", "publisher": pub_id})  # replay: free
    pub.signal.publish(feed, fact("e1", "stock", "v1", True))
    balance = lambda: as_org(db, org, "SELECT balance FROM billing_wallets WHERE org=:org")[0][0]
    assert balance() == 1
    reject(
        402,
        "insufficient_credits",
        pub.signal.publish,
        feed,
        fact("e2", "recall", "v1", False, complete=True),
    )
    assert feed_events(db, org, feed) == 1 and balance() == 1
    charges = as_org(
        db,
        org,
        "SELECT delta, product FROM billing_credit_entries WHERE org=:org ORDER BY created_at",
    )
    assert [tuple(c) for c in charges] == [(-3, "audit"), (-3, "audit")]


def test_signal_is_invisible_to_another_organization(db, transport, plans):
    plans()
    org_a, make_a = tenant(transport)
    _, owner = make_a("manager")
    pub_id, pub = make_a("observer")
    feed = owner.signal.register_feed({"request_id": "f", "publisher": pub_id})["id"]
    pub.signal.publish(feed, fact("e1", "stock", "v1", True))

    org_b, make_b = tenant(transport)
    _, intruder = make_b("manager")
    b_pub_id, b_pub = make_b("observer")
    claims = {"deliver": {"supports": [["stock"]]}}
    for call, args in [
        (intruder.signal.changes, (feed,)),
        (intruder.signal.cursor, (feed,)),
        (intruder.signal.ack, (feed, 1)),
        (intruder.signal.recheck, (feed, claims)),
        (intruder.signal.change_authority, (feed, pub_id, b_pub_id)),
        (b_pub.signal.publish, (feed, fact("x", "stock", "v2", True, "v1"))),
    ]:
        with pytest.raises(APIError) as err:
            call(*args)
        assert err.value.status in {403, 404}, (call, err.value)
    # A publisher key of A cannot be assigned to a feed of B.
    with pytest.raises(APIError) as err:
        intruder.signal.register_feed({"request_id": "g", "publisher": pub_id})
    assert err.value.status in {403, 404, 422}, err.value
    # Same request_id in B creates B's own feed, never A's.
    mine = intruder.signal.register_feed({"request_id": "f", "publisher": b_pub_id})["id"]
    assert intruder.signal.changes(mine)["events"] == []
    assert feed_events(db, org_a, feed) == 1
    # RLS: under B's tenant setting, A's row does not exist.
    query = "SELECT 1 FROM resources WHERE id=:id"
    assert len(as_org(db, org_a, query, id=feed)) == 1
    assert as_org(db, org_b, query, id=feed) == []


def test_pulse_cannot_use_another_organizations_verify_evidence(db, transport, plans):
    plans()
    a = World(transport)
    b = World(transport)
    job_a = a.mission("u1", "success")
    sid_b = b.session(["u1"])
    with pytest.raises(APIError) as err:
        b.observe(sid_b, "u1", job_a)
    assert (err.value.status, err.value.code) == (422, "evidence_not_found"), err.value
    status = b.pman.pulse.capability_status(sid_b)
    assert status["counts"].get("success", 0) == 0
    # B's keys see neither A's Verify job nor A's Pulse session.
    sid_a = a.session(["u1"])
    a.observe(sid_a, "u1", job_a)
    with pytest.raises(APIError) as err:
        b.pman.pulse.capability_status(sid_a)
    assert err.value.status in {403, 404}, err.value
    with pytest.raises(APIError) as err:
        b.vman.verify.status(job_a)
    assert err.value.status in {403, 404}, err.value
