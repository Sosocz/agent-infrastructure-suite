"""Bounded long polling: a waiting read returns as soon as data commits, never later than its bound, and
answers at once when every waiter slot is taken."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from tests.api.test_t75_signal import fact, team  # noqa: F401


def test_a_waiting_feed_read_returns_when_a_fact_is_published(team):  # noqa: F811
    keys, _ = team
    owner, consumer, pub = keys["owner"][1], keys["consumer"][1], keys["pub"][1]
    feed = owner.signal.register_feed({"request_id": "wait", "publisher": keys["pub"][0]})["id"]
    with ThreadPoolExecutor(1) as pool:
        started = time.monotonic()
        waiting = pool.submit(consumer.signal.changes, feed, wait=8)
        time.sleep(1)
        pub.signal.publish(feed, fact("s1", "stock", "v1", True))
        page = waiting.result(timeout=15)
    elapsed = time.monotonic() - started
    assert [e["fact"] for e in page["events"]] == ["stock"] and page["next"] == 1
    assert 0.9 < elapsed < 4, elapsed


def test_a_wait_ends_empty_at_its_bound(team):  # noqa: F811
    keys, _ = team
    feed = keys["owner"][1].signal.register_feed(
        {"request_id": "idle", "publisher": keys["pub"][0]}
    )["id"]
    started = time.monotonic()
    page = keys["consumer"][1].signal.changes(feed, wait=1)
    assert page["events"] == [] and 0.9 < time.monotonic() - started < 3


def test_no_free_waiter_slot_answers_at_once(team, monkeypatch):  # noqa: F811
    from backend.modules import waiting

    monkeypatch.setattr(waiting, "WAITERS", threading.BoundedSemaphore(1))
    assert waiting.WAITERS.acquire(blocking=False)
    try:
        keys, _ = team
        feed = keys["owner"][1].signal.register_feed(
            {"request_id": "busy", "publisher": keys["pub"][0]}
        )["id"]
        started = time.monotonic()
        assert keys["consumer"][1].signal.changes(feed, wait=8)["events"] == []
        assert time.monotonic() - started < 1.5
    finally:
        waiting.WAITERS.release()


def test_the_bound_is_enforced(team):  # noqa: F811
    from ais_client import APIError

    keys, _ = team
    feed = keys["owner"][1].signal.register_feed(
        {"request_id": "cap", "publisher": keys["pub"][0]}
    )["id"]
    with pytest.raises(APIError) as refused:
        keys["consumer"][1].signal.changes(feed, wait=60)
    assert refused.value.status == 422


def test_a_waiting_inbox_returns_when_a_member_writes(db):
    from ais_client import Client
    from fastapi.testclient import TestClient

    from backend.core import issue
    from backend.main import app
    from tests.api.test_sdk_products import Bridge

    org = uuid4().hex
    with TestClient(app) as transport:
        ids, clients = {}, {}
        for name, role in (("lead", "manager"), ("a", "agent"), ("b", "agent")):
            ids[name], key = issue(org, role, ["sync"])
            clients[name] = Client("http://127.0.0.1", key, transport=Bridge(transport))
        ws = clients["lead"].sync("create_workspace", request_id="w", members=[ids["a"], ids["b"]])[
            "workspace"
        ]
        with ThreadPoolExecutor(1) as pool:
            started = time.monotonic()
            waiting = pool.submit(clients["b"].sync_inbox, ws, wait=8)
            time.sleep(1)
            clients["a"].sync("send_message", request_id="m", workspace=ws, text="ready for review")
            box = waiting.result(timeout=15)
        assert [m["text"] for m in box["messages"]] == ["ready for review"] and box["unread"] == 1
        assert time.monotonic() - started < 4
