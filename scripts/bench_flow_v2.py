"""Authenticated loopback Flow workload on a disposable local PostgreSQL test database.

Run with python -m scripts.bench_flow_v2 OUTPUT after setting TEST_DATABASE_URL.
Every measured operation is checked against the final persisted effect count and budget.
"""

import argparse
import hashlib
import json
import math
import os
import platform
import statistics
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from uuid import uuid4

import httpx
from sqlalchemy import event, text

from demos.loopback import local_server, test_database
from scripts.bench_t78 import rss


def quantiles(values):
    ordered = sorted(values)
    return {
        "p50": statistics.median(ordered),
        "p95": ordered[math.ceil(0.95 * len(ordered)) - 1],
        "p99": ordered[math.ceil(0.99 * len(ordered)) - 1],
    }


def request(client, secret, method, path, body=None):
    response = client.request(method, path, json=body, headers={"X-API-Key": secret})
    response.raise_for_status()
    return response


def worker(args):
    base, jobs = args
    with httpx.Client(base_url=base + "/v1/", timeout=60, trust_env=False) as client:
        client.get("health").raise_for_status()
        rows = []
        cpu = time.process_time()
        active_start = time.perf_counter()
        for secret, tree, flow, index in jobs:
            body = {
                "op": "effect",
                "flow": flow,
                "epoch": 1,
                "key": f"effect-{index}",
                "right": "compute",
                "cost": 1,
                "payload_sha256": "a" * 64,
            }
            start = time.perf_counter()
            response = request(client, secret, "POST", f"sync/flows/{tree}/ops", body)
            rows.append(
                [
                    (time.perf_counter() - start) * 1000,
                    len(response.request.content),
                    len(response.content),
                ]
            )
        active_end = time.perf_counter()
        return (
            rows,
            time.process_time() - cpu,
            rss(),
            response.text,
            active_start,
            active_end,
            os.getpid(),
        )


def storage(engine, org):
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": org})
        return conn.execute(
            text("SELECT coalesce(sum(pg_column_size(r)),0) FROM resources r WHERE org=:org"),
            {"org": org},
        ).scalar_one()


def workload(
    base, engine, issue, revoke, *, flows, trees, concurrency, mode, operations, processes=False
):
    org = uuid4().hex
    keys = [issue(org, "manager", ["sync"])]
    keys.extend(issue(org, "agent", ["sync"]) for _ in range(7))
    owner = keys[0][1]
    deadline = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    targets = []
    tree_ids = []
    expected = Counter()
    try:
        with httpx.Client(base_url=base + "/v1/", timeout=60, trust_env=False) as client:
            for tree_index in range(trees):
                tree = request(
                    client,
                    owner,
                    "POST",
                    "sync/flows",
                    {
                        "request_id": f"tree-{tree_index}",
                        "flow": "root",
                        "rights": ["compute"],
                        "budget": (flows + 1) * (operations + 10),
                        "deadline": deadline,
                    },
                ).json()["tree"]
                tree_ids.append(tree)
                children = []
                for n in range(flows - 1):
                    kid, secret = keys[1 + n % 7]
                    flow = f"child-{n}"
                    request(
                        client,
                        owner,
                        "POST",
                        f"sync/flows/{tree}/ops",
                        {
                            "op": "spawn",
                            "parent": "root",
                            "child": flow,
                            "epoch": 1,
                            "rights": ["compute"],
                            "budget": operations + 10,
                            "holder": kid,
                        },
                    )
                    children.append((secret, tree, flow))
                if mode == "same" or not children:
                    targets.append((owner, tree, "root"))
                else:
                    targets.extend(children)

            batches = [[] for _ in range(concurrency)]
            for n in range(operations):
                target = targets[n % len(targets)]
                batches[n % concurrency].append((*target, n))
                expected[target[1], target[2]] += 1

            before_bytes = storage(engine, org)
            sql = Counter()
            sql_time = Counter()
            lock = Lock()

            def before(_conn, _cursor, statement, _params, context, _many):
                context.bench_start = time.perf_counter()

            def after(_conn, _cursor, statement, _params, context, _many):
                elapsed = time.perf_counter() - context.bench_start
                category = (
                    "meter"
                    if "usage_counters" in statement
                    else ("resources" if "resources" in statement else "other")
                )
                with lock:
                    sql[category] += 1
                    sql_time[category] += elapsed

            executor = ProcessPoolExecutor if processes else ThreadPoolExecutor
            event.listen(engine, "before_cursor_execute", before)
            event.listen(engine, "after_cursor_execute", after)
            try:
                # Wall clock includes client startup and queueing, as a batch user experiences it.
                cpu = time.process_time()
                start = time.perf_counter()
                with executor(concurrency) as pool:
                    results = list(pool.map(worker, [(base, b) for b in batches]))
                elapsed = time.perf_counter() - start
                api_cpu = time.process_time() - cpu
            finally:
                event.remove(engine, "before_cursor_execute", before)
                event.remove(engine, "after_cursor_execute", after)
            rows = [r for result in results for r in result[0]]
            assert len(rows) == operations
            active_elapsed = max(r[5] for r in results) - min(r[4] for r in results)
            after_bytes = storage(engine, org)
            for tree in tree_ids:
                view = request(client, owner, "GET", f"sync/flows/{tree}").json()
                assert view["effects"] == sum(n for (t, _), n in expected.items() if t == tree)
                assert len(view["flows"]) == flows
                for fid, flow in view["flows"].items():
                    assert flow["spent"] == expected[tree, fid]
                    assert flow["available"] >= 0
            return {
                "flows_per_tree": flows,
                "trees": trees,
                "workers": concurrency,
                "worker_type": "process" if processes else "thread",
                "mode": mode,
                "agents": len({target[0] for target in targets}),
                "operations": operations,
                "elapsed_s": elapsed,
                "throughput_ops_s": operations / elapsed,
                "active_throughput_ops_s": operations / active_elapsed,
                "active_elapsed_s": active_elapsed,
                "client_processes_observed": len({r[6] for r in results}),
                "latency_ms": quantiles([r[0] for r in rows]),
                "host_api_process_cpu_s": api_cpu,
                "client_process_cpu_s": sum(r[1] for r in results) if processes else None,
                "max_sampled_process_rss_bytes": max(r[2] for r in results),
                "api_process_rss_bytes": rss(),
                "request_body_bytes": sum(r[1] for r in rows),
                "response_body_bytes": sum(r[2] for r in rows),
                "logical_resource_bytes_delta": after_bytes - before_bytes,
                "sql_counts": dict(sql),
                "sql_elapsed_s": dict(sql_time),
                "external_spend": 0,
                "llm_tokens_consumed": 0,
                "invariants_verified": True,
                "last_response": json.loads(results[-1][3]),
            }
    finally:
        for kid, _ in keys:
            revoke(kid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--operations", type=int, default=200)
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 8, 16, 32])
    parser.add_argument("--flows", type=int, nargs="+", default=[1, 64, 256])
    parser.add_argument("--processes", action="store_true", help="also measure 8 client processes")
    parser.add_argument(
        "--pool-size",
        type=int,
        default=5,
        help="persistent connections; total checkout capacity stays at 15",
    )
    parser.add_argument(
        "--multi-only", action="store_true", help="only run the eight-tree workload"
    )
    args = parser.parse_args()
    if not 32 <= args.operations <= 2000 or any(not 1 <= c <= 32 for c in args.workers):
        parser.error("operations 32..2000, workers 1..32")
    if any(not 1 <= f <= 512 for f in args.flows):
        parser.error("flows 1..512")
    if not 1 <= args.pool_size <= 15:
        parser.error("pool size must be 1..15")
    test_database()
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")
    from sqlalchemy import create_engine

    from backend import core

    if args.pool_size != 5:
        # Test-only tuning, before the API imports the engine. Keep its 15-slot limiter valid.
        original = core.engine
        core.engine = create_engine(
            original.url,
            hide_parameters=True,
            pool_pre_ping=True,
            pool_size=args.pool_size,
            max_overflow=15 - args.pool_size,
        )
        original.dispose()
    engine, issue, revoke = core.engine, core.issue, core.revoke

    sources = [
        "backend/modules/flow.py",
        "backend/engines/flow.py",
        "backend/core.py",
        "backend/billing.py",
        "backend/main.py",
    ]

    def hashes():
        return {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in sources}

    with engine.connect() as conn:
        pg = conn.execute(text("SHOW server_version")).scalar_one()
    report = {
        "scope": "real loopback HTTP; PostgreSQL; one tenant per case; existing billing and ACLs",
        "limits": "operation latency includes HTTP but not executor queueing; throughput includes "
        "client startup; CPU/RSS sampled on Python processes, not PostgreSQL; body bytes exclude "
        "HTTP headers/TCP; storage is live resource tuples, excludes indexes/WAL/dead tuples",
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "postgresql": pg,
        "initial_sources": hashes(),
        "pool_size": engine.pool.size(),
        "total_checkout_capacity": 15,
        "cases": [],
    }
    with local_server() as base:

        def run(**kwargs):
            case = workload(base, engine, issue, revoke, operations=args.operations, **kwargs)
            report["cases"].append(case)
            print(
                {
                    k: case[k]
                    for k in (
                        "flows_per_tree",
                        "trees",
                        "workers",
                        "worker_type",
                        "mode",
                        "throughput_ops_s",
                        "latency_ms",
                    )
                },
                flush=True,
            )

        if not args.multi_only:
            for flows in args.flows:
                for workers in args.workers:
                    for mode in ("same", "distinct") if flows > 1 else ("same",):
                        run(flows=flows, trees=1, concurrency=workers, mode=mode)
        for workers in args.workers:
            run(flows=8, trees=8, concurrency=workers, mode="distinct")
        if args.processes:
            run(flows=8, trees=8, concurrency=8, mode="distinct", processes=True)
    report["final_sources"] = hashes()
    report["sources_unchanged"] = report["initial_sources"] == report["final_sources"]
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)


if __name__ == "__main__":
    main()
