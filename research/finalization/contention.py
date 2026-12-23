"""Local contention experiment, two single-slot workers, deterministic service requests."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random
from threading import Barrier, Lock

from backend.engines.topology import best_hint, solve

rng = Random(7216)
rows = []


def execute(tasks, plan):
    # Replay each resource's ordered queue, enforcing the chosen start times.
    start = time.monotonic_ns()
    slots = {"a": Lock(), "b": Lock()}
    records = {}

    def worker(agent):
        entries = sorted((s["start"], k) for k, s in plan.items() if s["agent"] == agent)
        for offset, name in entries:
            with slots[agent]:
                delay = offset / 1000 - (time.monotonic_ns() - start) / 1e9
                if delay > 0:
                    time.sleep(delay)
                before = time.monotonic_ns() - start
                time.sleep(tasks[name]["options"][agent]["duration"] / 1000)
                records[name] = (agent, before, time.monotonic_ns() - start)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(worker, slots))
    assert set(records) == set(tasks)
    return records


def race(workers):
    from uuid import uuid4

    from fastapi import HTTPException

    from backend.core import Context, engine, issue
    from backend.modules import sync

    assert engine.url.host == "127.0.0.1" and engine.url.database.endswith("_test")
    org, workspace = uuid4().hex, uuid4().hex
    agents = [issue(org, "agent", ["sync"])[0] for _ in range(workers)]
    gate = Barrier(workers, timeout=20)

    def contender(actor):
        gate.wait()
        before = time.monotonic_ns()
        try:
            with engine.begin() as conn:
                ctx = Context(conn, org, actor, "agent", ["sync"])
                ctx.sql("SELECT set_config('suite.org',:org,true)")
                sync.reserve(
                    ctx,
                    sync.Reserve(
                        workspace=workspace,
                        op="reserve",
                        resources=["one", "two"],
                        request_id=uuid4().hex,
                    ),
                )
            result = "held"
        except HTTPException as exc:
            assert exc.detail == "reserved"
            result = "conflict"
        return result, time.monotonic_ns() - before

    with ThreadPoolExecutor(workers) as pool:
        timings = list(pool.map(contender, agents))
    assert sum(state == "held" for state, _ in timings) == 1
    return timings


for size in (2, 8, 16):
    for trial in range(5):
        rows.append({"workers": size, "trial": trial, "sync": race(size)})
for trial in range(10):
    tasks = {
        str(i): {
            "parents": [],
            "options": {
                "a": {"cost": 1, "duration": rng.randint(5, 12)},
                "b": {"cost": 3, "duration": rng.randint(3, 8)},
            },
        }
        for i in range(8)
    }
    deadline = 40
    methods = ["hint", "solver"]
    rng.shuffle(methods)
    for method in methods:
        start = time.monotonic_ns()
        if method == "solver":
            result = solve(tasks, deadline, 24)
            plan = result["schedule"]
            status = result["status"]
        else:
            hint = best_hint(tasks, deadline, 24)
            plan = hint[0] if hint else None
            status = "feasible" if hint else "unknown"
        duration = time.monotonic_ns() - start
        rows.append(
            {
                "trial": trial,
                "method": method,
                "tasks": tasks,
                "deadline_ms": deadline,
                "status": status,
                "planning_ns": duration,
                "plan": plan,
                "observations": execute(tasks, plan) if plan else None,
            }
        )
with Path(__file__).with_name("contention.json").open("x") as output:
    json.dump(rows, output, indent=2)
