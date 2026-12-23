"""Compare existing Sync reservation listing with the targeted Flow lease projection."""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from uuid import uuid4

from sqlalchemy import event

from demos.loopback import local_server, test_database
from scripts.bench_t78 import rss, save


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

    from backend.core import engine, issue, revoke

    org = uuid4().hex
    manager_id, manager = issue(org, "manager", ["sync"])
    agent_id, agent = issue(org, "agent", ["sync"])
    queries = 0
    payload_sizes = []
    samples, responses = {}, {}

    def sql_query(*_):
        nonlocal queries
        queries += 1

    def record(response):
        response.read()
        payload_sizes.append((len(response.request.content), len(response.content)))
        return response

    event.listen(engine, "before_cursor_execute", sql_query)
    sources = ["backend/modules/discovery.py", "backend/modules/sync.py"]
    initial = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in sources}
    try:
        with local_server() as base, Client(base, manager) as caller, Client(base, agent) as holder:
            caller._http.event_hooks["response"].append(record)
            for size in (16, 128, 512):
                workspace = caller.sync(
                    "create_workspace", request_id=f"workspace-{size}", members=[agent_id]
                )["workspace"]
                names = [f"project/file-{i:04d}.py" for i in range(size)]
                for start in range(0, size, 64):
                    holder.sync(
                        "reserve",
                        request_id=f"reserve-{size}-{start}",
                        workspace=workspace,
                        resources=names[start : start + 64],
                        lease_seconds=3600,
                    )
                for wanted in (1, 8, 64):
                    selected = list(reversed(names[:wanted]))
                    selected.extend(f"absent-{i}" for i in range(wanted - len(selected)))
                    for attempt in range(24):
                        parity = {}
                        for mode in (
                            ("list", "projection") if attempt % 2 == 0 else ("projection", "list")
                        ):
                            payload_sizes.clear()
                            before = queries
                            cpu = time.process_time_ns()
                            start = time.perf_counter_ns()
                            if mode == "list":
                                response = caller.sync_reservations(workspace)
                                rows = {r["resource"]: r for r in response["reservations"]}
                                projected = [
                                    {
                                        "resource": name,
                                        "holder": rows[name]["owner"],
                                        "epoch": rows[name]["epoch"],
                                        "lease_expires_at": rows[name]["expires_at"],
                                    }
                                    for name in selected
                                    if name in rows
                                ]
                            else:
                                response = caller.reservation_flow(workspace, selected)
                                assert (
                                    response["cache_ttl_seconds"] == 0
                                    and not response["can_execute"]
                                )
                                projected = response["flows"]
                            elapsed = time.perf_counter_ns() - start
                            cpu_cost = time.process_time_ns() - cpu
                            parity[mode] = projected
                            if attempt >= 4:
                                label = f"{mode}_{size}_wanted_{wanted}"
                                assert len(payload_sizes) == 1
                                tx, rx = payload_sizes[0]
                                samples.setdefault(label, []).append(
                                    [
                                        elapsed / 1e6,
                                        cpu_cost / 1e6,
                                        queries - before,
                                        tx,
                                        rx,
                                        rss(),
                                    ]
                                )
                                responses[label] = json.dumps(
                                    response, separators=(",", ":"), ensure_ascii=False
                                )
                        assert parity["list"] == parity["projection"]
            # The projection additionally excludes a revoked holder; the old list is a
            # lease inventory and can still include its unexpired reservation.
            revoke(agent_id)
            assert caller.sync_reservations(workspace)["reservations"]
            assert caller.reservation_flow(workspace, [names[0]])["flows"] == []
    finally:
        event.remove(engine, "before_cursor_execute", sql_query)
        revoke(manager_id)
        revoke(agent_id)
    save(args.output, responses, samples)
    report = json.loads(args.output.read_text(encoding="utf-8"))
    report["workload"] = (
        "16/128/512 active reservations; 1/8/64 requested names; ABBA; exact parity on live eligible holders"
    )
    report["revoked_holder_excluded"] = True
    report["initial_sources"] = initial
    report["final_sources"] = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in sources}
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
