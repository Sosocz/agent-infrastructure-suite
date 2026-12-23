"""Internal credit registry on real PostgreSQL. Quotes are synthetic, signed before timing."""

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median

from http_measure import memory
from sqlalchemy import event

from backend.core import engine
from tests.api.test_c3_economic_reservations import bank

assert engine.url.database == "ais_c3_astra_test" and engine.url.host == "127.0.0.1"
local = threading.local()


@event.listens_for(engine, "before_cursor_execute")
def count(*args):
    if hasattr(local, "sql"):
        local.sql += 1


def trial(n, mode):
    econ, call, _, signed, _, actor, _, _ = bank.__wrapped__(engine)
    docs = [
        signed("same" if mode == "replay" else str(i), 70 if mode == "replay" else 10)
        for i in range(n)
    ]
    if mode=="replay":
        docs=[docs[0]]*n
    barrier = threading.Barrier(n, timeout=20)

    def reserve(i):
        from fastapi import HTTPException

        barrier.wait()
        start = time.perf_counter_ns()
        local.sql = 0
        try:
            result = call(econ.reserve_credits, "budget", *docs[i], who=actor)
            state = result["state"]
        except HTTPException as error:
            assert error.detail == "budget_exhausted"
            state = "refused"
        return {"ms": (time.perf_counter_ns() - start) / 1e6, "sql": local.sql, "status": state}

    before = memory(os.getpid())
    start = time.perf_counter_ns()
    with ThreadPoolExecutor(n) as pool:
        timings = list(pool.map(reserve, range(n)))
    elapsed = (time.perf_counter_ns() - start) / 1e6
    after = memory(os.getpid())
    start = time.perf_counter_ns()
    rebuilt = call(econ.rebuild_reservations, "budget")
    rebuild = (time.perf_counter_ns() - start) / 1e6
    assert rebuilt["projection_matches"]
    expected = 1 if mode == "replay" else min(n, 10)
    assert rebuilt["seq"] == expected
    return {
        "workers": n,
        "mode": mode,
        "elapsed_ms": elapsed,
        "attempts_s": n * 1000 / elapsed,
        "timings": timings,
        "rebuild_ms": rebuild,
        "unique_reservations": expected,
        "held": rebuilt["balance"]["held"],
        "cpu_ms": after["cpu_ms"] - before["cpu_ms"],
        "rss": after["rss"],
        "peak_rss": after["peak_rss"],
    }


rows = []
for n in (2, 8, 16, 32):
    for mode in ("replay", "distinct"):
        for i in range(3):
            rows.append(trial(n, mode) | {"trial": i})
with Path(__file__).with_name("economics-performance.json").open("x") as f:
    json.dump(rows, f, indent=2)
print(
    [
        (
            n,
            mode,
            round(
                median(r["elapsed_ms"] for r in rows if r["workers"] == n and r["mode"] == mode), 2
            ),
        )
        for n in (2, 8, 16, 32)
        for mode in ("replay", "distinct")
    ]
)
