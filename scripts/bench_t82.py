"""Compare sequential authenticated GET+digest verification with a single batch of local hashes."""

import argparse
import base64
import hashlib
import json
import os
import random
import time
from pathlib import Path
from uuid import uuid4

from ais_client import Client
from sqlalchemy import event

from demos.loopback import local_server, test_database
from scripts.bench_t78 import rss, save
from tests.api.test_t75_signal import fact


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    test_database()
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    from backend.core import engine, issue, revoke

    queries = 0

    @event.listens_for(engine, "before_cursor_execute")
    def record(*_):
        nonlocal queries
        queries += 1

    org = uuid4().hex
    mid, manager = issue(org, "manager", ["audit"])
    pid, publisher = issue(org, "observer", ["audit"])
    samples = {}
    results = {}
    try:
        with local_server() as base, Client(base, manager) as m, Client(base, publisher) as pub:
            feed = m.signal.register_feed({"request_id": "feed", "publisher": pid})["id"]
            rng = random.Random(82)
            tx = []
            rx = []

            def collect(response):
                response.read()
                tx.append(len(response.request.content))
                rx.append(len(response.content))

            m._http.event_hooks["response"].append(collect)
            for size, n in [(256, 1), (1024, 8), (16384, 8)]:
                copies = {}
                for j in range(n):
                    raw = rng.randbytes(size)
                    digest = hashlib.sha256(raw).hexdigest()
                    name = f"f{size}-{j}"
                    pub.signal.publish(feed, fact(name, name, digest, True))
                    receipt = m.publish_cached_artifact(
                        {
                            "feed": feed,
                            "fact": name,
                            "artifact_sha256": digest,
                            "content_b64": base64.b64encode(raw).decode(),
                        }
                    )
                    copies[receipt["id"]] = raw
                for i in range(24):
                    for mode in ("get", "check") if i % 2 == 0 else ("check", "get"):
                        label = f"{mode}_{size}x{n}"
                        before = queries
                        tx.clear()
                        rx.clear()
                        cpu = time.process_time_ns()
                        start = time.perf_counter_ns()
                        if mode == "get":
                            data = [m.cached_artifact(ident) for ident in copies]
                            for row in data:
                                raw = base64.b64decode(row["content_b64"], validate=True)
                                assert (
                                    raw == copies[row["id"]]
                                    and hashlib.sha256(raw).hexdigest() == row["artifact_sha256"]
                                )
                        else:
                            data = m.check_cached_artifacts(
                                [
                                    {
                                        "id": key,
                                        "artifact_sha256": hashlib.sha256(value).hexdigest(),
                                    }
                                    for key, value in copies.items()
                                ]
                            )
                            assert [r["id"] for r in data["items"]] == list(copies) and not data[
                                "can_execute"
                            ]
                        elapsed = time.perf_counter_ns() - start
                        cost = time.process_time_ns() - cpu
                        if i >= 4:
                            samples.setdefault(label, []).append(
                                [
                                    elapsed / 1e6,
                                    cost / 1e6,
                                    queries - before,
                                    sum(tx),
                                    sum(rx),
                                    rss(),
                                ]
                            )
                            results[label] = json.dumps(data, separators=(",", ":"))
    finally:
        event.remove(engine, "before_cursor_execute", record)
        revoke(mid)
        revoke(pid)
    save(args.output, results, samples)


if __name__ == "__main__":
    main()
