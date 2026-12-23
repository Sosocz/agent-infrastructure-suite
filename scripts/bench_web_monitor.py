"""Loopback HTTP source benchmark for WebMonitor conditional validation."""

import argparse
import json
import os
import random
import time
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from uuid import uuid4

from demos.loopback import local_server, test_database
from scripts.bench_flow_v2 import quantiles
from scripts.bench_t78 import rss


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    test_database()
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")
    from ais_client import Client
    from ais_client.web_monitor import WebMonitor

    from backend.core import issue, revoke

    payload = random.Random(84).randbytes(128 * 1024)
    checksum = sha256(payload).hexdigest()

    class Source(BaseHTTPRequestHandler):
        def do_GET(self):
            conditional = self.path == "/conditional"
            unchanged = conditional and self.headers.get("If-None-Match") == '"stable"'
            self.send_response(304 if unchanged else 200)
            if conditional:
                self.send_header("ETag", '"stable"')
            if not unchanged:
                self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if not unchanged:
                self.wfile.write(payload)

        def log_message(self, *_):
            pass

    org = uuid4().hex
    mid, manager = issue(org, "manager", ["audit"])
    pid, observer = issue(org, "observer", ["audit"])
    root = Path(".local") / f"c3-web-bench-{uuid4().hex[:8]}"
    root.mkdir()
    rows = {"full": [], "conditional": []}
    try:
        with (
            ThreadingHTTPServer(("127.0.0.1", 0), Source) as server,
            local_server() as base,
            Client(base, manager) as caller,
            Client(base, observer) as publisher,
        ):
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                monitors = {}
                for mode in rows:
                    feed = caller.signal.register_feed({"request_id": mode, "publisher": pid})["id"]
                    monitors[mode] = WebMonitor(
                        publisher,
                        feed=feed,
                        fact="page",
                        url=f"http://127.0.0.1:{server.server_port}/{mode}",
                        state_path=root / (mode + ".json"),
                        allow_loopback_http=True,
                    )
                for i in range(24):
                    for mode in ("full", "conditional") if i % 2 == 0 else ("conditional", "full"):
                        cpu = time.process_time_ns()
                        start = time.perf_counter_ns()
                        result = monitors[mode].poll()
                        elapsed = (time.perf_counter_ns() - start) / 1e6
                        cost = (time.process_time_ns() - cpu) / 1e6
                        assert result["seq"] == i + 1 and result["digest"] == checksum
                        assert result["http_status"] == (
                            304 if mode == "conditional" and i else 200
                        )
                        if i >= 4:
                            rows[mode].append([elapsed, cost, result["body_bytes"], rss()])
                for mode, monitor in monitors.items():
                    assert caller.signal.changes(monitor.feed)["head"] == 24
            finally:
                server.shutdown()
                thread.join(5)
    finally:
        revoke(mid)
        revoke(pid)
    report = {
        "scope": "loopback origin 128 KiB, unchanged representation, 4 warmups per mode, "
        "then 20 polls per mode; real Signal publication and durable checkpoint "
        "each poll; source body bytes exclude headers/TCP; no paid or LLM calls",
        "external_spend": 0,
        "llm_tokens_consumed": 0,
        "cases": {},
    }
    for mode, samples in rows.items():
        report["cases"][mode] = {
            "n": len(samples),
            "latency_ms": quantiles([r[0] for r in samples]),
            "cpu_ms_total": sum(r[1] for r in samples),
            "source_body_bytes": sum(r[2] for r in samples),
            "max_sampled_rss_bytes": max(r[3] for r in samples),
            "samples": samples,
        }
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)
    print({k: (v["latency_ms"], v["source_body_bytes"]) for k, v in report["cases"].items()})


if __name__ == "__main__":
    main()
