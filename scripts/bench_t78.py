"""Loopback HTTP on an isolated test tenant. No model or external service calls."""

import argparse
import ctypes
import json
import math
import os
import statistics
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import event


def rss():
    # PROCESS_MEMORY_COUNTERS on 64-bit Windows
    data = (ctypes.c_uint64 * 10)()
    ctypes.windll.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(ctypes.windll.kernel32.GetCurrentProcess())
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
        handle, ctypes.byref(data), ctypes.sizeof(data)
    ):
        raise ctypes.WinError()
    return data[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    from demos.loopback import local_server, test_database

    test_database()
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    from backend.core import engine, issue, revoke

    count = 0

    @event.listens_for(engine, "before_cursor_execute")
    def record(*_):
        nonlocal count
        count += 1

    owner, key = issue(uuid4().hex, "manager", ["sync", "audit"])
    results = {}
    samples = {}
    try:
        with (
            local_server() as base,
            httpx.Client(
                base_url=base + "/v1/",
                headers={"X-API-Key": key},
                trust_env=False,
            ) as c,
        ):

            def post(path, body):
                r = c.post(path, json=body)
                r.raise_for_status()
                return r

            ws = post(
                "sync", {"op": "create_workspace", "request_id": "bench", "members": []}
            ).json()["workspace"]
            post(
                "sync/attention/policy",
                {"workspace": ws, "budget": 10000, "interval_seconds": 3600},
            )
            deadline = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
            tree = post(
                "sync/flows",
                {
                    "request_id": "root",
                    "flow": "root",
                    "rights": ["compute"],
                    "budget": 10000,
                    "deadline": deadline,
                },
            ).json()["tree"]

            def measure(label, path, body, track=True):
                before = count
                cpu = time.process_time_ns()
                start = time.perf_counter_ns()
                r = post(path, body)
                elapsed = time.perf_counter_ns() - start
                cost = time.process_time_ns() - cpu
                if track:
                    samples.setdefault(label, []).append(
                        [
                            elapsed / 1e6,
                            cost / 1e6,
                            count - before,
                            len(r.request.content),
                            len(r.content),
                            rss(),
                        ]
                    )
                    results[label] = r.text
                return r.json()

            for i in range(24):
                track = i >= 4
                measure(
                    "flow_effect",
                    f"sync/flows/{tree}/ops",
                    {
                        "op": "effect",
                        "flow": "root",
                        "epoch": 1,
                        "key": str(i),
                        "right": "compute",
                        "cost": 1,
                        "payload_sha256": "b" * 64,
                    },
                    track,
                )
                for k in range(8):
                    measure(
                        "enqueue",
                        "sync/attention",
                        {
                            "workspace": ws,
                            "recipient": owner,
                            "request_id": f"q{i}-{k}",
                            "text": "Check the proposed change",
                            "priority": k,
                            "cost": 1,
                            "deadline": deadline,
                        },
                        track,
                    )
                drain = measure("drain_8", "sync/attention/drain", {"workspace": ws}, track)
                assert len(set(drain["delivered"])) == 8 and not drain["approval_granted"]
                measure("drain_empty", "sync/attention/drain", {"workspace": ws}, track)
            assert c.get("sync/flows/" + tree).json()["effects"] == 24
    finally:
        event.remove(engine, "before_cursor_execute", record)
        revoke(owner)
    save(args.output, results, samples)


def save(output, results, samples):
    # Use the project cache directly. Refuse missing tokenizer data before invoking tiktoken.
    cached = Path(".local/t76/encoding/fb374d419588a4632f3f557e76b4b70aebbca790")
    if not cached.is_file():
        raise FileNotFoundError(cached)
    program = (
        "import json,sys,tiktoken; e=tiktoken.get_encoding('o200k_base');"
        "print(json.dumps({k:len(e.encode(v)) for k,v in json.load(sys.stdin).items()}))"
    )
    tokens = json.loads(
        subprocess.check_output(
            [".local/t76/env/Scripts/python", "-c", program],
            input=json.dumps(results),
            text=True,
            env=os.environ | {"TIKTOKEN_CACHE_DIR": str(cached.parent.resolve())},
        )
    )
    report = {
        "scope": "sequential loopback, one persistent connection, 4 warmups, CPU and RSS include client and API only, SQL counts exclude transaction commands, no inference or paid calls",
        "external_spend": 0,
        "cases": {},
    }
    for label, rows in samples.items():
        times, cpu, queries, tx, rx, memory = map(list, zip(*rows, strict=True))
        report["cases"][label] = {
            "n": len(rows),
            "median_ms": statistics.median(times),
            "p95_ms": sorted(times)[math.ceil(0.95 * len(rows)) - 1],
            "calls_per_active_s": 1000 * len(rows) / sum(times),
            "cpu_ms_mean": statistics.mean(cpu),
            "max_sampled_rss_bytes": max(memory),
            "sql_mean": statistics.mean(queries),
            "request_bytes_mean": statistics.mean(tx),
            "response_bytes_mean": statistics.mean(rx),
            "last_response_tokens_o200k": tokens[label],
            "samples": rows,
        }
    with output.open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2)
    print({k: (round(v["median_ms"], 2), v["sql_mean"]) for k, v in report["cases"].items()})


if __name__ == "__main__":
    main()
