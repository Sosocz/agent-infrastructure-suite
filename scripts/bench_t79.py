"""Real loopback REST + Postgres. Test-only identities, no provider calls or paid work."""

import argparse
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import event

from demos.loopback import local_server, test_database
from scripts.bench_t78 import rss, save
from tests.test_preview_engine import model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    test_database()
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    from backend.core import engine, issue, revoke

    count = 0

    @event.listens_for(engine, "before_cursor_execute")
    def record(*_):
        nonlocal count
        count += 1

    org = uuid4().hex
    keys = []
    samples = {}
    results = {}
    try:
        for i in range(3):
            keys.append(
                issue(org, "agent" if i else "manager", ["sync"] if i else ["sync", "audit"])
            )
        with local_server() as base, httpx.Client(base_url=base + "/v1/", trust_env=False) as c:

            def call(who, path, body=None, case=None, method="POST"):
                before = count
                cpu = time.process_time_ns()
                start = time.perf_counter_ns()
                r = c.request(method, path, headers={"X-API-Key": keys[who][1]}, json=body)
                elapsed = time.perf_counter_ns() - start
                cost = time.process_time_ns() - cpu
                r.raise_for_status()
                if case and i >= 4:
                    samples.setdefault(case, []).append(
                        [
                            elapsed / 1e6,
                            cost / 1e6,
                            count - before,
                            len(r.request.content),
                            len(r.content),
                            rss(),
                        ]
                    )
                    results[case] = r.text
                return r.json()

            deadline = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
            preview = call(0, "audit/preview", model() | {"request_id": "case"})
            tree = call(
                0,
                "sync/flows",
                {
                    "request_id": "f",
                    "flow": "root",
                    "budget": 100,
                    "deadline": deadline,
                    "rights": ["preview.read_state"],
                },
            )["tree"]
            call(
                0,
                f"sync/flows/{tree}/ops",
                {
                    "op": "spawn",
                    "parent": "root",
                    "child": "job",
                    "epoch": 1,
                    "holder": keys[1][0],
                    "rights": ["preview.read_state"],
                    "budget": 100,
                },
            )
            for i in range(24):
                grant = call(
                    0,
                    "sync/preview-grants",
                    {
                        "request_id": str(i),
                        "tree": tree,
                        "node": "job",
                        "epoch": 1,
                        "beneficiary": keys[1][0],
                        "expires_at": deadline,
                        "preview_id": preview["id"],
                        "alternative": "both",
                        "scenario": "partial",
                    },
                    "grant",
                )
                used = call(1, "sync/preview-grants/" + grant["id"] + "/use", case="use")
                assert not used["can_execute"] and used["state"] == "partial"
                ws = call(
                    0,
                    "sync",
                    {
                        "op": "create_workspace",
                        "request_id": "w" + str(i),
                        "members": [k[0] for k in keys],
                    },
                )["workspace"]
                root = "sync/exchanges/" + ws
                for j in range(3):
                    call(
                        j,
                        "sync",
                        {
                            "op": "reserve",
                            "workspace": ws,
                            "request_id": "r" + str(i),
                            "resources": [str(j)],
                        },
                    )
                    call(
                        j,
                        root + "/offers",
                        {
                            "request_id": "publish",
                            "resource": str(j),
                            "wants": [str((j + 1) % 3)],
                            "epoch": 1,
                        },
                        "offer",
                    )
                (plan,) = call(0, root, case="discover", method="GET")["cycles"]
                for j in range(3):
                    result = call(
                        j, root + "/" + plan["id"] + "/accept", case="vote" if j < 2 else "settle"
                    )
                    assert result["settled"] == (j == 2)
                assert {r["owner"] for r in result["held"]} == {k[0] for k in keys}
                checked = call(0, root + "/" + plan["id"], case="receipt", method="GET")
                assert checked == result and all(r["epoch"] == 2 for r in result["held"])
            assert call(0, "sync/flows/" + tree, method="GET")["effects"] == 24
    finally:
        event.remove(engine, "before_cursor_execute", record)
        for kid, _ in keys:
            revoke(kid)
    save(args.output, results, samples)


if __name__ == "__main__":
    main()
