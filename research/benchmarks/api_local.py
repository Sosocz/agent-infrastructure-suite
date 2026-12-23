"""T06: HTTP + SDK + Uvicorn + real PostgreSQL, one client, no Internet."""

import argparse
import json
import platform
from hashlib import sha256
from math import ceil
from statistics import median
from time import perf_counter_ns

from demos.loopback import local_suite


def run(n, repeats):
    times = {}

    def timed(label, fn, *args, **kwargs):
        start = perf_counter_ns()
        value = fn(*args, **kwargs)
        times.setdefault(label, []).append(perf_counter_ns() - start)
        return value

    items = {f"doc{i}": 1 for i in range(n)}
    claims = [{"item": key, "status": "success"} for key in items]
    proofs = [dict(c, sha256=sha256(c["item"].encode()).hexdigest()) for c in claims[: 9 * n // 10]]
    with local_suite() as (manager, agent, observer):
        for i in range(repeats + 1):
            job = timed("create", manager.create_job, items)["id"]
            timed("contract", manager.create_contract, job, minimum_coverage="1")
            for label, client, rows in [("claim", agent, claims), ("observe", observer, proofs)]:
                timed(
                    label,
                    client.record,
                    {"job_id": job, "event_id": label, "data": {"items": rows}},
                )
            result = timed("open_read", manager.coverage, job)
            closed = timed("close", manager.close_job, job)
            frozen = timed("closed_read", manager.coverage, job)
            replay = timed("replay", manager.replay, job)
            if (
                not replay["matches"]
                or any(
                    row["validated"] != len(proofs) or row["overclaimed"] != n - len(proofs)
                    for row in (result, closed, frozen)
                )
                or closed["contract"]["valid"]
            ):
                raise ValueError("coverage or replay disagreement")
            audit = manager.create_job(items)["id"]
            manager.create_contract(
                audit,
                minimum_coverage="0.95",
                certification={"mode": "statistical", "risk_limit": "0.05"},
            )
            response = timed("statistical_plan", manager.audit, audit, unit_cost_micros=1000)
            if response["plan"]["exhaustive"]["checks"] != n or response["checked"] != 0:
                raise ValueError("unexpected plan")
    stats = {}
    for name, all_times in times.items():
        samples = all_times[1:]
        stats[name] = {
            "p50_ms": round(median(samples) / 1e6, 3),
            "p95_ms": round(sorted(samples)[ceil(len(samples) * 0.95) - 1] / 1e6, 3),
            "samples_ns": samples,
        }
    return stats


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--sizes", nargs="+", type=int, default=[100, 1000, 10000])
    cli.add_argument("--repeats", type=int, default=20)
    options = cli.parse_args()
    if not 1 <= options.repeats <= 100 or any(not 10 <= n <= 10000 for n in options.sizes):
        cli.error("Use sizes 10..10000 and 1..100 repeats")
    print(
        json.dumps(
            {
                "system": platform.system(),
                "python": platform.python_version(),
                "repeats": options.repeats,
                "workloads": {n: run(n, options.repeats) for n in options.sizes},
            },
            indent=2,
        )
    )
