"""T72-C2. Measure warm engine and ASGI latency in separate, fresh processes."""

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
import tracemalloc
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import median
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

CASES = (
    "independence_max",
    "independence_max_api",
    "topology_max",
    "topology_max_api",
    "topology_timeout",
    "r15_128_strata",
)


def rss():
    """OS process peak and current resident bytes. Includes native allocations and imports."""
    if sys.platform == "win32":
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("faults", wintypes.DWORD),
                ("peak", ctypes.c_size_t),
                ("working", ctypes.c_size_t),
                ("rest", ctypes.c_size_t * 6),
            ]

        info = Counters()
        info.cb = ctypes.sizeof(info)
        query = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
        query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        query.restype = wintypes.BOOL
        if not query(wintypes.HANDLE(-1), ctypes.byref(info), info.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return {"current": info.working, "peak": info.peak}
    fields = {
        line.split(":")[0]: int(line.split()[1]) * 1024
        for line in Path("/proc/self/status").read_text().splitlines()
        if line.startswith(("VmHWM:", "VmRSS:"))
    }
    return {"current": fields["VmRSS"], "peak": fields["VmHWM"]}


def summary(samples):
    ordered = sorted(samples)
    return {f"p{p}": ordered[ceil(len(samples) * p / 100) - 1] for p in (50, 95)} | {
        "max": max(samples)
    }


def sample_audit():
    from backend import sampling

    groups = {
        f"group{i}": {
            "items": [f"item{i}-{j}" for j in range(32)],
            "tolerance": 3,
            "risk": "0.000390625",
        }
        for i in range(128)
    }
    body = {
        "items": {key: 1 for g in groups.values() for key in g["items"]},
        "strata": groups,
        "contract": {
            "minimum_coverage": "0.9",
            "certification": {"risk_limit": "0.05", "prior": [1, 1]},
        },
        "audit": sampling.start({}),
    }
    cov = {"missing": [], "failed_items": [], "impossible_items": [], "conflicts": []}
    return lambda: sampling.state(body, cov)


def measure(case, count):
    from tests.independent.test_t72_c2_engines import max_provenance, max_schedule

    measures = []
    queries = []
    statuses = Counter()
    spec = None
    with ExitStack() as stack:
        if case.startswith("topology"):
            from ortools.sat.python import cp_model

            from backend.engines import topology

            original = cp_model.CpSolver.solve

            def timed(self, *args, **kw):
                result = original(self, *args, **kw)
                measures.append(self.wall_time * 1000)
                return result

            stack.enter_context(patch.object(cp_model.CpSolver, "solve", timed))
            spec = max_schedule()
            endpoint = "topology/solve"

            def invoke():
                return topology.solve(**spec, seconds=1e-9 if case == "topology_timeout" else 1.0)
        elif case.startswith("independence"):
            from backend.engines import independence

            spec = max_provenance()
            endpoint = "independence/analyze"

            def invoke():
                return independence.analyze(**spec)
        else:
            invoke = sample_audit()
        if case.endswith("_api"):
            from fastapi.testclient import TestClient
            from sqlalchemy import event
            from sqlalchemy.engine import make_url

            url = make_url(os.environ["DATABASE_URL"])
            if url.host not in ("127.0.0.1", "localhost") or not url.database.endswith("_test"):
                raise RuntimeError("local isolated test DB required")
            from backend.core import engine, issue
            from backend.main import app

            _, key = issue(uuid4().hex, "manager", [endpoint.split("/")[0]])
            client = stack.enter_context(TestClient(app, headers={"X-API-Key": key}))

            @event.listens_for(engine, "before_cursor_execute")
            def sql(*args):
                queries.append(1)

            stack.callback(event.remove, engine, "before_cursor_execute", sql)

            def invoke():
                response = client.post("/v1/" + endpoint, json=spec | {"request_id": uuid4().hex})
                response.raise_for_status()
                return response.json()["result"]

        def validate(result):
            if case.startswith("topology"):
                assert result["total_cost"] == 0 and result["makespan"] == 128
                assert result["objective_bound"] == result["objective"] == 128
                return result["solver_status"] + "/" + result["solution_source"]
            if case.startswith("independence"):
                assert result["lower"] == result["upper"] == 112 and len(result["selected"]) == 112
                return result["method"]
            assert len(result["strata"]) == 128 and result["checked"] == 4096
            assert result["state"] == "proved"
            return "proved"

        for _ in range(3):
            validate(invoke())
        before = rss()
        measures.clear()
        queries.clear()
        samples = []
        start_cpu = time.process_time_ns()
        for _ in range(count):
            start = time.perf_counter_ns()
            value = invoke()
            samples.append((time.perf_counter_ns() - start) / 1e6)
            statuses[validate(value)] += 1
        cpu = (time.process_time_ns() - start_cpu) / 1e6
        after = rss()
    return {
        "n": count,
        "warmup": 3,
        "latency_ms": summary(samples),
        "samples_ms": samples,
        "cpu_process_ms": cpu,
        "per_second": 1000 * count / sum(samples),
        "rss_before": before,
        "rss_after": after,
        "status": dict(statuses),
        "sql_per_call": len(queries) / count,
        "solver_wall_ms": summary(measures) if measures else None,
    }


def control():
    """Matched A/A runs for the 100-singleton alert. Both source files must be identical."""
    from backend.engines import independence

    name = "backend/engines/independence.py"
    baseline = json.loads(Path(__file__).with_name("baseline.json").read_bytes())
    with ZipFile("AIS-CHATGPT-REVIEW.zip") as archive:
        original = archive.read(name)
    assert Path(name).read_bytes() == original
    fingerprint = sha256(original).hexdigest()
    assert fingerprint == baseline["sha256"][name]
    origins = {str(i): {str(i)} for i in range(100)}
    trials = {"A": [], "B": []}
    for pair in range(64):
        for key in "AB" if pair % 2 == 0 else "BA":
            independence.disjoint(origins)
            samples = []
            tracemalloc.start()
            try:
                for _ in range(30):
                    start = time.perf_counter_ns()
                    result = independence.disjoint(origins)
                    samples.append((time.perf_counter_ns() - start) / 1e6)
                    assert result["lower"] == result["upper"] == 100
            finally:
                tracemalloc.stop()
            trials[key].append(summary(samples) | {"per_second": 30000 / sum(samples)})
    metrics = {
        k: {name: median(row[name] for row in values) for name in values[0]}
        for k, values in trials.items()
    }
    return {
        "source_sha256": fingerprint,
        "repetitions": 30,
        "pairs": 64,
        "median": metrics,
        "trials": trials,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--control", action="store_true")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.control:
        print(json.dumps(control(), sort_keys=True))
        return
    if args.case:
        print(json.dumps(measure(args.case, args.count)))
        return
    results = {}
    for case in CASES:
        reply = subprocess.run(
            [sys.executable, __file__, "--case", case, "--count", str(args.count)],
            stdout=subprocess.PIPE,
            check=True,
            timeout=240,
        )
        value = json.loads(reply.stdout)
        results[case] = value
        print(case, value["latency_ms"], value["status"], flush=True)
    if args.out:
        with args.out.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(results, out, indent=2, sort_keys=True)
            out.write("\n")


if __name__ == "__main__":
    main()
