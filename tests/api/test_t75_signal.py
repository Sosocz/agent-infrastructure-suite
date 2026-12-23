"""Signal -> Recheck: a disconnected consumer resumes on its persistent cursor, receives the
correction and revises its conclusion, without loss or duplicate application."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from ais_client import APIError, Client
from ais_client.signal import SignalFollower
from fastapi.testclient import TestClient

from tests.api.test_sdk_products import Bridge

CLAIMS = {
    "deliver": {"supports": [["stock"]], "excludes": ["recall"]},
    "buy": {"supports": [["deliver"]]},
}


def fact(event_id, name, version, present, previous=None, complete=False, ttl=86400):
    return {
        "event_id": event_id,
        "fact": name,
        "previous_version": previous,
        "version": version,
        "observed_at": (datetime.now(UTC) - timedelta(seconds=5)).isoformat(),
        "ttl_seconds": ttl,
        "present": present,
        "coverage_complete": complete,
    }


@pytest.fixture
def team(db):
    from backend.core import issue
    from backend.main import app

    org = uuid4().hex
    with TestClient(app) as transport:

        def make(role):
            kid, key = issue(org, role, ["audit"])
            return kid, Client("http://127.0.0.1", key, transport=Bridge(transport))

        keys = {
            "owner": make("manager"),
            "consumer": make("manager"),
            "second": make("manager"),
            "pub": make("observer"),
            "pub2": make("observer"),
        }
        yield (
            keys,
            lambda key: Client(
                "http://127.0.0.1", key._http.headers["X-API-Key"], transport=Bridge(transport)
            ),
        )


def setup_feed(keys):
    owner, pub = keys["owner"][1], keys["pub"][1]
    feed = owner.signal.register_feed({"request_id": "stock", "publisher": keys["pub"][0]})["id"]
    pub.signal.publish(feed, fact("s1", "stock", "v1", True))
    pub.signal.publish(feed, fact("r1", "recall", "v1", False, complete=True))
    return feed


def test_disconnected_consumer_revises_after_correction(team, tmp_path):
    keys, reconnect = team
    feed = setup_feed(keys)
    pub = keys["pub"][1]
    state = tmp_path / "consumer.json"
    first = SignalFollower(keys["consumer"][1], feed, CLAIMS, state).sync()
    assert first["conclusions"] == {"deliver": "supported", "buy": "supported"}
    assert first["applied"] == 2 and first["revisions"] == 0

    # The consumer is disconnected. The source is corrected; the publisher retries once.
    correction = fact("s2", "stock", "v2", False, previous="v1", complete=True)
    receipt = pub.signal.publish(feed, correction)
    assert pub.signal.publish(feed, correction) == receipt  # duplicate delivery to the server
    pub.signal.publish(feed, fact("o1", "other", "v1", True))  # unrelated change

    # A fresh process with a new client and the same local state resumes on the cursor.
    with reconnect(keys["consumer"][1]) as client:
        assert client.signal.cursor(feed)["cursor"] == 2
        resumed = SignalFollower(client, feed, CLAIMS, state).sync()
    assert resumed["delivered"] == 2 and resumed["duplicates_skipped"] == 0
    assert resumed["conclusions"] == {"deliver": "contradicted", "buy": "contradicted"}
    assert resumed["revisions"] == 1 and resumed["applied"] == 4
    again = SignalFollower(keys["consumer"][1], feed, CLAIMS, state).sync()
    assert again["delivered"] == 0 and again["revisions"] == 1

    # The historical evaluation at the old sequence is unchanged.
    old = keys["consumer"][1].signal.recheck(feed, CLAIMS, at_seq=2)
    assert old["claims"]["buy"] == "supported" and old["versions"]["stock"] == "v1"


def test_lost_acknowledgement_is_redelivered_once_applied(team, tmp_path):
    keys, _ = team
    feed = setup_feed(keys)
    state = tmp_path / "c.json"
    follower = SignalFollower(keys["consumer"][1], feed, CLAIMS, state)
    follower.sync()
    keys["pub"][1].signal.publish(feed, fact("s2", "stock", "v2", False, "v1", True))
    with pytest.raises(ConnectionError):
        follower.sync(crash_before_ack=True)  # applied and saved, acknowledgement lost
    assert keys["consumer"][1].signal.cursor(feed)["cursor"] == 2
    out = follower.sync()
    assert out["delivered"] == 1 and out["duplicates_skipped"] == 1
    assert out["revisions"] == 1 and out["conclusions"]["buy"] == "contradicted"


def test_idle_consumer_rechecks_expired_facts(team, tmp_path, monkeypatch):
    from backend.modules import signal

    keys, _ = team
    feed = setup_feed(keys)
    state = tmp_path / "idle.json"
    follower = SignalFollower(keys["consumer"][1], feed, CLAIMS, state)
    first = follower.sync()
    assert first["conclusions"]["buy"] == "supported"
    evaluate = signal.recheck.evaluate
    monkeypatch.setattr(
        signal.recheck,
        "evaluate",
        lambda spec, now: evaluate(spec, now + timedelta(days=2)),
    )
    resumed = SignalFollower(keys["consumer"][1], feed, CLAIMS, state).sync()
    assert resumed["applied"] == first["applied"]
    assert resumed["delivered"] == 0
    assert resumed["conclusions"]["buy"] == "recheck"
    assert resumed["revisions"] == 1
    assert follower.sync()["revisions"] == 1


def test_missing_local_state_rebuilds_at_acknowledged_cursor(team, tmp_path):
    keys, _ = team
    feed = setup_feed(keys)
    consumer = keys["consumer"][1]
    first = SignalFollower(consumer, feed, CLAIMS, tmp_path / "old.json").sync()
    restored = SignalFollower(consumer, feed, CLAIMS, tmp_path / "restored.json").sync()
    assert restored["applied"] == first["applied"] == 2
    assert restored["conclusions"] == first["conclusions"]
    assert restored["delivered"] == 0


def test_state_from_another_feed_is_rejected(team, tmp_path):
    keys, _ = team
    feed = setup_feed(keys)
    consumer = keys["consumer"][1]
    state = tmp_path / "shared.json"
    SignalFollower(consumer, feed, CLAIMS, state).sync()
    with pytest.raises(ValueError, match="feed"):
        SignalFollower(consumer, "different-feed", CLAIMS, state).sync()


def test_concurrent_corrections_authority_and_cursors(team):
    keys, _ = team
    feed = setup_feed(keys)
    pub, owner = keys["pub"][1], keys["owner"][1]

    def correct(letter):
        try:
            return pub.signal.publish(feed, fact("c" + letter, "stock", "v" + letter, False, "v1"))[
                "seq"
            ]
        except APIError as exc:
            return exc.code

    with ThreadPoolExecutor(2) as pool:
        results = dict(zip("ab", pool.map(correct, ["a", "b"]), strict=True))
    assert sorted(map(str, results.values())) == ["3", "stale_version"]
    winner = "v" + next(k for k, v in results.items() if v == 3)
    with pytest.raises(APIError, match="version_exists"):
        pub.signal.publish(feed, fact("x", "recall", "v1", False, "v1"))
    with pytest.raises(APIError, match="event_id_conflict"):
        pub.signal.publish(feed, fact("s1", "stock", "v9", True, "v1"))

    # Authority change is journaled; the previous publisher is refused afterwards.
    with pytest.raises(APIError, match="stale_authority"):
        owner.signal.change_authority(feed, keys["pub2"][0], keys["pub"][0])
    owner.signal.change_authority(feed, keys["pub"][0], keys["pub2"][0])
    with pytest.raises(APIError) as err:
        pub.signal.publish(feed, fact("late", "stock", "v4", True, winner))
    assert err.value.status == 403
    keys["pub2"][1].signal.publish(feed, fact("new", "stock", "v4", True, winner))
    kinds = [e["kind"] for e in owner.signal.changes(feed, after=0)["events"]]
    assert kinds == ["fact", "fact", "fact", "authority", "fact"]

    # Each consumer key has its own cursor, which never moves backwards.
    second = keys["second"][1]
    assert second.signal.cursor(feed)["cursor"] == 0
    second.signal.ack(feed, 3)
    with pytest.raises(APIError, match="cursor_backwards"):
        second.signal.ack(feed, 2)
    with pytest.raises(APIError, match="invalid_cursor"):
        second.signal.ack(feed, 99)
    assert second.signal.changes(feed)["after"] == 3
    assert keys["consumer"][1].signal.cursor(feed)["cursor"] == 0
    with pytest.raises(APIError) as err:
        keys["pub"][1].signal.changes(feed)
    assert err.value.status == 403


def test_pagination_and_expiry(team, tmp_path):
    keys, _ = team
    owner, pub = keys["owner"][1], keys["pub"][1]
    feed = owner.signal.register_feed({"request_id": "many", "publisher": keys["pub"][0]})["id"]
    prev = None
    for i in range(130):
        pub.signal.publish(feed, fact(f"e{i}", "stock", f"v{i}", True, prev))
        prev = f"v{i}"
    page = keys["consumer"][1].signal.changes(feed)
    assert len(page["events"]) == 100 and page["has_more"]
    claims = {"buy": {"supports": [["stock"]]}}
    out = SignalFollower(keys["consumer"][1], feed, claims, tmp_path / "s.json").sync()
    assert out["applied"] == 130 and out["delivered"] == 130
    pub.signal.publish(feed, fact("old", "stock", "v-old", True, prev, ttl=1))
    out = SignalFollower(keys["consumer"][1], feed, claims, tmp_path / "s.json").sync()
    # Observed in the past with a 1 s TTL: Recheck asks for a re-read, never "supported".
    assert out["conclusions"]["buy"] == "recheck" and out["revisions"] == 1


class Counting:
    """Counts HTTP calls made through one SDK client."""

    def __init__(self, client):
        self.client, self.calls = client, 0
        original = client._call

        def counted(*a, **k):
            self.calls += 1
            return original(*a, **k)

        client._call = counted


def test_against_polling_knowledge_sources(team, tmp_path):
    """Best simple path with the same rights: poll every source, then call Recheck."""
    keys, _ = team
    from backend.core import issue

    owner, pub = keys["owner"][1], keys["pub"][1]
    n = 30  # Recheck accepts at most 32 members per alternative
    claims = {"go": {"supports": [[f"f{i}" for i in range(n)]]}}
    feed = owner.signal.register_feed({"request_id": "wide", "publisher": keys["pub"][0]})["id"]
    for i in range(n):
        pub.signal.publish(feed, fact(f"p{i}", f"f{i}", "v1", True))
    consumer = Counting(keys["consumer"][1])
    follower = SignalFollower(consumer.client, feed, claims, tmp_path / "w.json")
    follower.sync()
    consumer.calls = 0
    follower.sync()  # idle: nothing changed
    idle_signal = consumer.calls
    pub.signal.publish(feed, fact("fix", "f7", "v2", False, "v1", True))
    consumer.calls = 0
    out = follower.sync()
    changed_signal = consumer.calls
    assert out["conclusions"]["go"] == "contradicted" and out["revisions"] == 1
    # Polling baseline: one status read per dependency plus one Recheck call, every time.
    polling = n + 1
    assert (idle_signal, changed_signal) == (2, 3)
    assert polling == 31 and idle_signal < polling and changed_signal < polling
    _ = issue  # same organization rights; Knowledge grant not needed by Signal consumers
