"""HTTP observations through real Signal APIs; source transport and retries are independently controlled."""

import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import httpx
import pytest
from ais_client.web_monitor import WebMonitor

from tests.api.test_t75_signal import team  # noqa:F401


@pytest.fixture
def origin():
    state = {"body": b"private-representation-6915", "etag": '"v1"', "calls": [], "status": None}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state["calls"].append(self.headers.get("If-None-Match"))
            status = state["status"]
            if status is None:
                status = 304 if self.headers.get("If-None-Match") == state["etag"] else 200
            self.send_response(status)
            self.send_header("ETag", state["etag"])
            if status == 200:
                self.send_header("Content-Length", str(len(state["body"])))
            if status == 302:
                self.send_header("Location", "/untrusted")
            self.end_headers()
            if status == 200:
                self.wfile.write(state["body"])

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/private?secret=query-value", state
        finally:
            server.shutdown()
            thread.join(5)


def register(fixture):
    keys, _ = fixture
    manager, publisher = keys["owner"][1], keys["pub"][1]
    feed = manager.signal.register_feed({"request_id": "monitor", "publisher": keys["pub"][0]})[
        "id"
    ]
    return manager, publisher, feed


def test_real_http_conditional_revalidation_change_and_withdrawal(team, origin, tmp_path):  # noqa:F811
    manager, publisher, feed = register(team)
    url, source = origin
    path = tmp_path / "web.json"
    monitor = WebMonitor(
        publisher,
        feed=feed,
        fact="page",
        url=url,
        state_path=path,
        headers={"Authorization": "Bearer local-only-secret"},
        allow_loopback_http=True,
    )
    first = monitor.poll()
    assert first["validation"] == "full" and first["seq"] == 1
    assert first["digest"] == sha256(source["body"]).hexdigest()
    second = monitor.poll()
    assert second["validation"] == "strong_etag" and second["body_bytes"] == 0
    assert second["digest"] == first["digest"] and second["version"] != first["version"]
    assert source["calls"] == [None, '"v1"']
    source.update(body=b"changed private body", etag='"v2"')
    third = monitor.poll()
    assert third["validation"] == "full" and third["digest"] != first["digest"]
    claims = {"usable": {"supports": [["page"]]}}
    assert manager.signal.recheck(feed, claims)["claims"]["usable"] == "supported"
    source["status"] = 302
    fourth = monitor.poll()
    assert fourth["validation"] == "unknown" and fourth["digest"] is None
    assert len(source["calls"]) == 4  # no redirect request
    assert manager.signal.recheck(feed, claims)["claims"]["usable"] == "recheck"
    serialized = path.read_text() + json.dumps(manager.signal.changes(feed, after=0))
    for private in (
        "private-representation-6915",
        "changed private body",
        "local-only-secret",
        "query-value",
    ):
        assert private not in serialized
    with pytest.raises(ValueError, match="another HTTP observation"):
        WebMonitor(
            publisher, feed=feed, fact="other", url=url, state_path=path, allow_loopback_http=True
        ).poll()


def test_recover_exact_publication_after_lost_response(team, origin, tmp_path, monkeypatch):  # noqa:F811
    manager, publisher, feed = register(team)
    url, source = origin
    path = tmp_path / "pending.json"
    args = {
        "feed": feed,
        "fact": "page",
        "url": url,
        "state_path": path,
        "allow_loopback_http": True,
    }
    original = publisher.signal.publish

    def lose_response(*args, **kwargs):
        original(*args, **kwargs)
        raise httpx.ReadTimeout("private connection details")

    with monkeypatch.context() as patch:
        patch.setattr(publisher.signal, "publish", lose_response)
        assert WebMonitor(publisher, **args).poll() == {"status": "pending", "can_execute": False}
    pending = json.loads(path.read_text())["pending"]
    assert len(manager.signal.changes(feed)["events"]) == 1
    recovered = WebMonitor(publisher, **args).poll()
    assert recovered["recovered_pending"] and recovered["seq"] == 1
    assert recovered["version"] == pending["publication"]["version"]
    assert source["calls"] == [None]
    assert len(manager.signal.changes(feed)["events"]) == 1
    assert json.loads(path.read_text())["pending"] is None


def test_weak_validator_fallback_and_oversize_withdrawal(team, tmp_path):  # noqa:F811
    manager, publisher, feed = register(team)
    calls = []

    def origin(request):
        calls.append(request.headers.get("if-none-match"))
        if len(calls) == 1:
            return httpx.Response(200, headers={"ETag": '"v1"'}, content=b"one")
        if len(calls) == 2:
            return httpx.Response(304, headers={"ETag": 'W/"v1"'})
        if len(calls) == 3:
            return httpx.Response(200, headers={"ETag": '"v2"'}, content=b"two")
        return httpx.Response(200, content=b"x" * 100)

    monitor = WebMonitor(
        publisher,
        feed=feed,
        fact="page",
        url="https://example.test/data",
        state_path=tmp_path / "weak.json",
        max_bytes=16,
        transport=httpx.MockTransport(origin),
    )
    assert monitor.poll()["digest"] == sha256(b"one").hexdigest()
    got = monitor.poll()
    assert calls == [None, '"v1"', None] and got["digest"] == sha256(b"two").hexdigest()
    assert monitor.poll()["validation"] == "unknown"
    assert (
        manager.signal.recheck(feed, {"query": {"supports": [["page"]]}})["claims"]["query"]
        == "recheck"
    )


def test_two_pollers_share_one_fenced_checkpoint(team, origin, tmp_path):  # noqa:F811
    manager, publisher, feed = register(team)
    url, source = origin
    args = {
        "feed": feed,
        "fact": "page",
        "url": url,
        "state_path": tmp_path / "shared.json",
        "allow_loopback_http": True,
    }
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: WebMonitor(publisher, **args).poll(), range(2)))
    assert sorted(result["seq"] for result in results) == [1, 2]
    records = manager.signal.changes(feed)["events"]
    assert records[1]["previous_version"] == records[0]["version"]
    assert source["calls"] == [None, '"v1"']


def test_untrusted_url_and_override_are_rejected(team, tmp_path):  # noqa:F811
    _, publisher, feed = register(team)
    args = {"feed": feed, "fact": "page", "state_path": tmp_path / "unused.json"}
    for url in (
        "http://example.test",
        "https://user:password@example.test",
        "file:///private.txt",
        "https://example.test/#fragment",
    ):
        with pytest.raises(ValueError):
            WebMonitor(publisher, url=url, **args)
    with pytest.raises(ValueError, match="reserved"):
        WebMonitor(publisher, url="https://example.test", headers={"Host": "other.test"}, **args)


def test_no_store_and_streaming_limit(team, tmp_path):  # noqa:F811
    _, publisher, feed = register(team)
    calls = []

    class Chunks(httpx.SyncByteStream):
        def __iter__(self):
            yield b"12345"
            yield b"67890"

    def origin(request):
        calls.append(request.headers.get("if-none-match"))
        if len(calls) <= 2:
            return httpx.Response(
                200, headers={"ETag": '"v1"', "Cache-Control": "no-store"}, content=b"one"
            )
        return httpx.Response(200, stream=Chunks())

    monitor = WebMonitor(
        publisher,
        feed=feed,
        fact="page",
        url="https://example.test/data",
        state_path=tmp_path / "stream.json",
        max_bytes=8,
        transport=httpx.MockTransport(origin),
    )
    assert monitor.poll()["validation"] == "full"
    assert monitor.poll()["validation"] == "full"
    assert calls == [None, None]
    oversized = monitor.poll()
    assert oversized["validation"] == "unknown" and oversized["body_bytes"] == 10


def test_revoked_publisher_cannot_publish_new_observation(team, tmp_path):  # noqa:F811
    from backend.core import revoke

    manager, publisher, feed = register(team)
    keys, _ = team
    monitor = WebMonitor(
        publisher,
        feed=feed,
        fact="page",
        url="https://example.test/data",
        state_path=tmp_path / "revoked.json",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"body")),
    )
    revoke(keys["pub"][0])
    assert monitor.poll() == {"status": "blocked", "signal_status": 401, "can_execute": False}
    assert manager.signal.changes(feed)["events"] == []
