"""Signal v2: legacy migration, immutable history, bounded facts and restricted runtime."""

import base64
import json
import os
import secrets
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from ais_client import APIError
from psycopg import sql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.api.test_t75_signal import fact, team  # noqa:F401


def legacy_feed(db, keys, count=2):
    manager = keys["owner"][1]
    feed = manager.signal.register_feed({"request_id": "legacy", "publisher": keys["pub"][0]})["id"]
    org = None
    with db.begin() as conn:
        org = conn.execute(
            text("SELECT org FROM api_keys WHERE id=:id"), {"id": keys["owner"][0]}
        ).scalar_one()
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        header = conn.execute(
            text("SELECT body FROM resources WHERE org=:org AND kind='signal_v1' AND id=:feed"),
            {"org": org, "feed": feed},
        ).scalar_one()
        observed = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
        # v1 stored Pydantic's UTC JSON representation (Z).
        observed = observed.replace("+00:00", "Z")
        events = []
        checksum = sha256(b"artifact").hexdigest()
        for i in range(count):
            events.append(
                {
                    "event_id": f"legacy-{i}",
                    "fact": "page",
                    "previous_version": events[-1]["version"] if events else None,
                    "version": checksum + f".{i}",
                    "observed_at": observed,
                    "ttl_seconds": 86400,
                    "present": True,
                    "coverage_complete": False,
                    "invalidated": False,
                    "seq": i + 1,
                    "kind": "fact",
                    "received_at_us": int(datetime.now(UTC).timestamp() * 1_000_000),
                    "publisher": keys["pub"][0],
                }
            )
        body = {k: v for k, v in header.items() if k not in ("format", "head")}
        body.update(events=events, cursors={keys["consumer"][0]: count - 1})
        conn.execute(
            text("""UPDATE resources SET body=cast(:body AS jsonb)
            WHERE org=:org AND kind='signal_v1' AND id=:feed"""),
            {"org": org, "feed": feed, "body": json.dumps(body)},
        )
    return org, feed, events, checksum


def payload(event):
    return {
        k: v for k, v in event.items() if k not in ("seq", "kind", "received_at_us", "publisher")
    }


def receipt(event):
    # Changes nests optional fields as null; the publication endpoint omits them.
    return {k: v for k, v in event.items() if v is not None}


def test_legacy_history_cache_and_concurrent_conversion(db, team):  # noqa:F811
    keys, _ = team
    manager, publisher, consumer = (keys[name][1] for name in ("owner", "pub", "consumer"))
    org, feed, events, checksum = legacy_feed(db, keys)
    old_page = manager.signal.changes(feed, after=0)["events"]
    assert consumer.signal.cursor(feed)["cursor"] == 1
    old = manager.publish_cached_artifact(
        {
            "feed": feed,
            "fact": "page",
            "artifact_sha256": checksum,
            "content_b64": base64.b64encode(b"artifact").decode(),
        }
    )
    assert manager.cached_artifact(old["id"])["validated_seq"] == 2
    assert publisher.signal.publish(feed, payload(events[-1])) == receipt(old_page[-1])

    def correct(n):
        try:
            return publisher.signal.publish(
                feed, fact(f"new-{n}", "page", checksum + f".new{n}", True, events[-1]["version"])
            )["seq"]
        except APIError as error:
            return error.code

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(correct, range(2)))
    assert sorted(map(str, outcomes)) == ["3", "stale_version"]
    assert manager.signal.changes(feed, after=0)["events"][:2] == old_page
    assert publisher.signal.publish(feed, payload(events[-1])) == receipt(old_page[-1])
    assert consumer.signal.cursor(feed)["cursor"] == 1
    assert consumer.signal.ack(feed, 3)["cursor"] == 3
    assert manager.cached_artifact(old["id"])["validated_seq"] == 3
    assert (
        manager.check_cached_artifacts([{"id": old["id"], "artifact_sha256": checksum}])["items"][
            0
        ]["validated_seq"]
        == 3
    )
    assert (
        manager.signal.recheck(feed, {"q": {"supports": [["page"]]}}, at_seq=1)["versions"]["page"]
        == events[0]["version"]
    )
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        header = conn.execute(
            text("SELECT body FROM resources WHERE org=:org AND kind='signal_v1' AND id=:feed"),
            {"org": org, "feed": feed},
        ).scalar_one()
        assert header["format"] == 2 and header["head"] == 3
        assert "events" not in header and "cursors" not in header
        assert (
            conn.execute(
                text("SELECT count(*) FROM signal_events WHERE org=:org AND feed=:feed"),
                {"org": org, "feed": feed},
            ).scalar_one()
            == 3
        )


def test_legacy_full_feed_can_continue_with_historical_replay(db, team):  # noqa:F811
    keys, _ = team
    _, feed, events, checksum = legacy_feed(db, keys, count=2048)
    manager, publisher, consumer = (keys[name][1] for name in ("owner", "pub", "consumer"))
    new = publisher.signal.publish(
        feed, fact("beyond", "page", checksum + ".beyond", True, events[-1]["version"])
    )
    assert new["seq"] == 2049
    assert receipt(consumer.signal.changes(feed)["events"][-1]) == new
    assert manager.signal.changes(feed, after=0, limit=1)["events"][0]["event_id"] == "legacy-0"
    assert publisher.signal.publish(feed, payload(events[0]))["seq"] == 1
    assert (
        manager.signal.recheck(feed, {"q": {"supports": [["page"]]}}, at_seq=17)["versions"]["page"]
        == events[16]["version"]
    )
    assert (
        manager.signal.recheck(feed, {"q": {"supports": [["page"]]}})["versions"]["page"]
        == new["version"]
    )


def test_fact_limit_preserves_renewals(team, monkeypatch):  # noqa:F811
    from backend.modules import signal_journal

    keys, _ = team
    manager, publisher = keys["owner"][1], keys["pub"][1]
    feed = manager.signal.register_feed({"request_id": "limit", "publisher": keys["pub"][0]})["id"]
    monkeypatch.setattr(signal_journal, "MAX_FACTS", 2)
    publisher.signal.publish(feed, fact("one", "one", "v1", True))
    publisher.signal.publish(feed, fact("two", "two", "v1", True))
    with pytest.raises(APIError, match="feed_fact_limit"):
        publisher.signal.publish(feed, fact("three", "three", "v1", True))
    assert publisher.signal.publish(feed, fact("renew", "one", "v2", True, "v1"))["seq"] == 3


def test_changes_snapshot_after_concurrent_publication(team, monkeypatch):  # noqa:F811
    from backend.modules import signal_journal

    keys, _ = team
    manager, publisher = keys["owner"][1], keys["pub"][1]
    feed = manager.signal.register_feed({"request_id": "snapshot", "publisher": keys["pub"][0]})[
        "id"
    ]
    publisher.signal.publish(feed, fact("one", "page", "v1", True))
    original = signal_journal.changes

    def interleave(ctx, feed, after, limit):
        publisher.signal.publish(feed, fact("two", "page", "v2", True, "v1"))
        manager.signal.ack(feed, 1)
        return original(ctx, feed, after, limit)

    monkeypatch.setattr(signal_journal, "changes", interleave)
    page = manager.signal.changes(feed)
    assert page["head"] == 2 and page["cursor"] == 1 and page["after"] == 1
    assert [entry["seq"] for entry in page["events"]] == [2]


def test_pinned_recheck_stays_historical_when_head_advances(team, monkeypatch):  # noqa:F811
    from backend.modules import signal_journal

    keys, _ = team
    manager, publisher = keys["owner"][1], keys["pub"][1]
    feed = manager.signal.register_feed({"request_id": "pinned", "publisher": keys["pub"][0]})["id"]
    publisher.signal.publish(feed, fact("one", "page", "v1", True))
    original = signal_journal.current_snapshot

    def interleave(ctx, feed):
        publisher.signal.publish(feed, fact("two", "page", "v2", False, "v1", True))
        return original(ctx, feed)

    with monkeypatch.context() as patch:
        patch.setattr(signal_journal, "current_snapshot", interleave)
        older = manager.signal.recheck(feed, {"q": {"supports": [["page"]]}}, at_seq=1)
    assert older["seq"] == 1 and older["versions"]["page"] == "v1"
    assert older["claims"]["q"] == "supported"
    latest = manager.signal.recheck(feed, {"q": {"supports": [["page"]]}})
    assert latest["seq"] == 2 and latest["claims"]["q"] == "contradicted"


def test_runtime_signal_migration_and_immutable_journal(db, team):  # noqa:F811
    from backend import SCHEMA_REVISION
    from backend.admin import grant_runtime

    keys, _ = team
    org, feed, events, _ = legacy_feed(db, keys)
    admin = make_url(os.environ["TEST_ADMIN_DATABASE_URL"])
    role, password = "ais_signal_test_" + uuid4().hex[:12], secrets.token_urlsafe(32)
    with psycopg.connect(
        admin.set(drivername="postgresql").render_as_string(hide_password=False), autocommit=True
    ) as conn:
        conn.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS NOINHERIT "
                "NOCREATEDB NOCREATEROLE NOREPLICATION"
            ).format(sql.Identifier(role), sql.Literal(password))
        )
    with db.begin() as conn:
        assert grant_runtime(conn, role)["schema"] == SCHEMA_REVISION
    url = db.url.set(username=role, password=password)
    runtime = create_engine(url, hide_parameters=True)
    try:
        with runtime.begin() as conn:
            assert not conn.execute(
                text("SELECT has_any_column_privilege(current_user,'signal_events','UPDATE')")
            ).scalar_one()
            assert not conn.execute(
                text("SELECT has_table_privilege(current_user,'signal_events','DELETE')")
            ).scalar_one()
    finally:
        runtime.dispose()
    env = os.environ | {
        "DATABASE_URL": url.render_as_string(hide_password=False),
        "TEST_DATABASE_URL": url.render_as_string(hide_password=False),
        "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "sdk" / "python"),
    }
    env.pop("TEST_ADMIN_DATABASE_URL", None)
    program = """
import json,sys
from ais_client import Client
from demos.loopback import local_server
data=json.load(sys.stdin)
with local_server() as base, Client(base,data['manager']) as m, Client(base,data['publisher']) as p:
    old=p.signal.publish(data['feed'],data['old'])
    assert old['seq']==1
    new=p.signal.publish(data['feed'],data['new'])
    assert new['seq']==3
    assert p.signal.publish(data['feed'],data['old'])==old
    assert m.signal.changes(data['feed'],after=0)['head']==3
    assert m.signal.ack(data['feed'],3)['cursor']==3
"""
    data = {
        "manager": keys["owner"][1]._http.headers["X-API-Key"],
        "publisher": keys["pub"][1]._http.headers["X-API-Key"],
        "feed": feed,
        "old": payload(events[0]),
        "new": fact("new", "page", "v3", True, events[-1]["version"]),
    }
    subprocess.run(
        [sys.executable, "-c", program],
        input=json.dumps(data),
        text=True,
        env=env,
        check=True,
        timeout=60,
        capture_output=True,
    )
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:other,true)"), {"other": uuid4().hex})
        assert (
            conn.execute(
                text("SELECT count(*) FROM signal_events WHERE org=:org AND feed=:feed"),
                {"org": org, "feed": feed},
            ).scalar_one()
            == 0
        )
