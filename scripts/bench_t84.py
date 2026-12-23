"""Measure the incremental cost of pinning an existing Audit plan to a Sync task."""

import argparse
import os
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from uuid import uuid4

import httpx
from ais_client import Client
from sqlalchemy import event

from demos.loopback import local_server, test_database
from scripts.bench_t78 import rss, save
from tests.independent.test_observation import example


def main():
    parser = argparse.ArgumentParser(description=__doc__)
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

    owner, key = issue(uuid4().hex, "manager", ["audit", "sync"])
    responses = {}
    samples = defaultdict(list)
    try:
        with (
            local_server() as base,
            Client(base, key) as sdk,
            httpx.Client(
                base_url=base + "/v1/", headers={"X-API-Key": key}, trust_env=False
            ) as api,
        ):
            workspace = sdk.sync("create_workspace", request_id="bench", members=[])["workspace"]
            plan = sdk.plan_observations(example() | {"request_id": "plan"})
            spec = {
                "workspace": workspace,
                "measurement": plan["result"]["tree"]["name"],
                "unit": "bits",
                "max_age_seconds": 30,
                "deadline": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            }
            for i in range(24):
                for label in ("unlinked", "linked") if i % 2 == 0 else ("linked", "unlinked"):
                    body = spec | {"request_id": f"{label}-{i}"}
                    if label == "linked":
                        body["plan_id"] = plan["id"]
                    before, start_cpu, start = queries, process_time_ns(), perf_counter_ns()
                    response = api.post("sync/observations", json=body)
                    response.raise_for_status()
                    receipt = response.json()
                    elapsed = (perf_counter_ns() - start) / 1e6
                    cpu = (process_time_ns() - start_cpu) / 1e6
                    assert receipt["workspace"] == workspace and not receipt["can_execute"]
                    if i >= 4:
                        samples[label].append(
                            [
                                elapsed,
                                cpu,
                                queries - before,
                                len(response.request.content),
                                len(response.content),
                                rss(),
                            ]
                        )
                        responses[label] = response.text
    finally:
        event.remove(engine, "before_cursor_execute", record)
        revoke(owner)
    save(args.output, responses, samples)


if __name__ == "__main__":
    main()
