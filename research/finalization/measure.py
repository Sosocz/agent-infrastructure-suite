"""Local PostgreSQL measurement, with synthetic tenants only."""

import json
import os
import platform
import sys
import time
import tracemalloc
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import event
from sqlalchemy.engine import make_url

url = make_url(os.environ["DATABASE_URL"])
assert url.host in ("127.0.0.1", "localhost") and url.database.endswith("_test")
command.upgrade(Config("alembic.ini"), "head")
from backend.core import Context, engine, issue
from backend.engines import independence, topology, transfers
from backend.modules import runtime, sync

org = uuid4().hex
source = issue(org, "agent", ["sync"])[0]
queries = []


@event.listens_for(engine, "before_cursor_execute")
def count(*args):
    queries.append(1)


def measure(fn, repetitions=30):
    fn()
    samples = []
    queries.clear()
    tracemalloc.start()
    start = time.process_time_ns()
    for _ in range(repetitions):
        before = time.perf_counter_ns()
        value = fn()
        samples.append((time.perf_counter_ns() - before) / 1e6)
    cpu = time.process_time_ns() - start
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    ordered = sorted(samples)
    return {
        "ms": samples,
        "p50": ordered[(repetitions - 1) // 2],
        "p95": ordered[(95 * repetitions - 1) // 100],
        "p99": ordered[(99 * repetitions - 1) // 100],
        "cpu_ms": cpu / 1e6,
        "peak_bytes": peak,
        "sql": len(queries) / repetitions,
        "bytes": len(json.dumps(value).encode()),
        "per_second": 1000 * repetitions / sum(samples),
    }


def acquire():
    with engine.begin() as conn:
        ctx = Context(conn, org, source, "agent", ["sync"])
        ctx.sql("SELECT set_config('suite.org',:org,true)")
        cmd = sync.Reserve(
            op="reserve",
            request_id=uuid4().hex,
            workspace="a" * 32,
            resources=[uuid4().hex for _ in range(n)],
        )
        return sync.reserve(ctx, cmd)


results = {"python": sys.version, "platform": platform.platform()}
for n in (1, 8, 32):
    results[f"sync{n}"] = measure(acquire)
from types import SimpleNamespace

fact = SimpleNamespace(seq=1, at_ms=0, kind="approval_observed", expires_ms=2, binding_sha256="b")
results["verify"] = measure(lambda: runtime.advance(runtime.initial(), fact, "b"), 500)
for n in (10, 100, 1000):
    graph = {str(i): [str(i - 1)] if i else [] for i in range(n)}
    origins = {k: {k} for k in graph}
    results[f"transfer{n}"] = measure(
        lambda graph=graph: sorted(transfers.descendants(graph, {"0"}))
    )
    results[f"independence{n}"] = measure(lambda origins=origins: independence.disjoint(origins))
tasks = {
    str(i): {
        "parents": [],
        "options": {"a": {"cost": 1, "duration": 2}, "b": {"cost": 2, "duration": 1}},
    }
    for i in range(6)
}
results["topology"] = measure(lambda: topology.solve(tasks, 6, 12), 12)
if hasattr(runtime, "dispatch_once"):
    from contextlib import contextmanager

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    manager = issue(org, "manager", ["verify"])[0]
    worker = issue(org, "agent", ["verify"])[0]
    provider = Ed25519PrivateKey.generate()
    intent = runtime.Intent(
        action="fixture",
        target="target",
        version="1",
        policy="1" * 64,
        provider="mock",
        provider_key=provider.public_key().public_bytes_raw().hex(),
        parameters={"quantity": 1},
    )

    @contextmanager
    def transaction(role="agent"):
        with engine.begin() as conn:
            ctx = Context(conn, org, worker if role == "agent" else manager, role, ["verify"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            yield ctx

    def lifecycle():
        approval = uuid4().hex
        with transaction("manager") as ctx:
            runtime.approve(ctx, approval, worker, intent, time.time_ns() // 1000000 + 60000)
        with transaction() as ctx:
            operation = runtime.consume(ctx, approval, intent)
        with transaction() as ctx:
            epoch = runtime.fence_worker(ctx, approval, intent, 0)
        signature = runtime.dispatch_once(
            transaction,
            approval,
            intent,
            epoch,
            lambda attempt: provider.sign(runtime.proof_bytes(attempt, "confirmed")),
        )
        with transaction("manager") as ctx:
            return runtime.reconcile(ctx, operation, "confirmed", signature)

    results["verify_effect"] = measure(lifecycle)
with Path(__file__).with_name(sys.argv[1] + ".json").open("x") as f:
    json.dump(results, f, indent=2)
