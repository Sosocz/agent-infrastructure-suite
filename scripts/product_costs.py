"""Measure small real AIS HTTP operations on an isolated local test database, without paid services."""

import json
import os
import platform
import statistics
import time
from hashlib import sha256
from uuid import uuid4

import httpx
from sqlalchemy import event

from demos.loopback import local_server


def measure():
    with local_server() as base:
        from backend.core import engine, issue, revoke

        org = uuid4().hex
        modules = ["verify", "audit", "transfers", "independence", "topology", "sync"]
        manager_id, manager = issue(org, "manager", modules)
        observer_id, _ = issue(org, "observer", ["verify", "audit"])
        agent_id, _ = issue(org, "agent", ["sync"])
        if os.getenv("AIS_COST_BENCH_CREDITS") == "1":
            from backend import billing, credits
            from backend.core import Context

            # This harness owns a new synthetic tenant and a process-local catalogue.
            billing.DEFAULT_PLANS["free"] = billing.DEFAULT_PLANS["free"] | {"credit_costs": {}}
            with engine.begin() as conn:
                ctx = Context(conn, org, manager_id, "manager", modules)
                ctx.sql("SELECT set_config('suite.org',:org,true)")
                credits.change(ctx, 10000, "benchmark", "operator-fixture")
        queries = 0

        def sql(*args):
            nonlocal queries
            queries += 1

        event.listen(engine, "before_cursor_execute", sql)
        rows = []
        try:
            with httpx.Client(
                base_url=base, headers={"X-API-Key": manager}, trust_env=False, timeout=30
            ) as client:
                for size in (1, 10, 100):
                    names = [f"i{i}" for i in range(size)]
                    for product in modules:
                        for repeat in range(20):
                            rid = uuid4().hex
                            if product == "verify":
                                path = "verify/prepare"
                                body = {
                                    "request_id": rid,
                                    "observer": observer_id,
                                    "revision": "r1",
                                    "criterion_sha256": "a" * 64,
                                    "artifacts": dict.fromkeys(names, "b" * 64),
                                }
                            elif product == "audit":
                                path = "audit/prepare"
                                body = {
                                    "request_id": rid,
                                    "observer": observer_id,
                                    "consent": True,
                                    "minimum_coverage": "0.5",
                                    "risk_limit": "0.05",
                                    "campaign": {
                                        "family": rid,
                                        "revision": "r1",
                                        "criterion_sha256": "a" * 64,
                                        "budget": "0.05",
                                        "artifacts": {
                                            n: sha256((rid + n).encode()).hexdigest() for n in names
                                        },
                                    },
                                }
                                if size == 1:
                                    # Nonzero tolerated defect population is required by statistical consent.
                                    body["campaign"]["artifacts"]["extra"] = "b" * 64
                            elif product == "transfers":
                                path = "transfers/validate"
                                body = {
                                    "goal": "measure",
                                    "dependencies": {name: [] for name in names},
                                    "completed": [],
                                }
                            elif product == "independence":
                                path = "independence/analyze"
                                body = {
                                    "request_id": rid,
                                    "graph": {n: [f"s{i}"] for i, n in enumerate(names)},
                                    "origins": {f"s{i}": f"source{i}" for i in range(size)},
                                    "evidence": names,
                                }
                            elif product == "topology":
                                path = "topology/solve"
                                body = {
                                    "request_id": rid,
                                    "tasks": {
                                        n: {
                                            "parents": [],
                                            "options": {"worker": {"duration": 1, "cost": 1}},
                                        }
                                        for n in names
                                    },
                                    "deadline": size,
                                    "budget": size,
                                }
                            else:
                                path = "sync"
                                body = {
                                    "op": "create_workspace",
                                    "request_id": rid,
                                    "members": [agent_id],
                                }
                            before = queries
                            cpu = time.process_time_ns()
                            start = time.perf_counter_ns()
                            response = client.post("/v1/" + path, json=body)
                            elapsed = time.perf_counter_ns() - start
                            cpu = time.process_time_ns() - cpu
                            if response.status_code != 200:
                                raise RuntimeError(
                                    f"{product}: HTTP {response.status_code} {response.text[:400]}"
                                )
                            rows.append(
                                {
                                    "product": product,
                                    "size": size,
                                    "repeat": repeat,
                                    "ns": elapsed,
                                    "app_client_cpu_ns": cpu,
                                    "sql": queries - before,
                                    "bytes": len(response.content),
                                }
                            )
        finally:
            event.remove(engine, "before_cursor_execute", sql)
            for identity in (manager_id, observer_id, agent_id):
                revoke(identity)
        summaries = []
        for product in modules:
            for size in (1, 10, 100):
                group = [r for r in rows if r["product"] == product and r["size"] == size]
                times = sorted(r["ns"] / 1e6 for r in group)
                summaries.append(
                    {
                        "product": product,
                        "size": size,
                        "samples": len(group),
                        "p50_ms": statistics.median(times),
                        "p95_ms": times[18],
                        "mean_app_client_cpu_ms": statistics.mean(
                            r["app_client_cpu_ns"] / 1e6 for r in group
                        ),
                        "mean_sql": statistics.mean(r["sql"] for r in group),
                        "mean_bytes": statistics.mean(r["bytes"] for r in group),
                    }
                )
        return {
            "python": platform.python_version(),
            "os": platform.platform(),
            "scope": "single HTTP operation, synthetic inputs; CPU includes app/client, excludes PostgreSQL",
            "notes": "Sync measures workspace creation with one member for every size label. Twenty samples support only a descriptive p95, no p99 or capacity claim.",
            "summaries": summaries,
            "rows": rows,
        }


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
