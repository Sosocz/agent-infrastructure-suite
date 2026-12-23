"""Measure the local AIS HTTP API. Synthetic identity, dedicated PostgreSQL only."""

import contextvars
import ctypes
import json
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from uuid import uuid4

import httpx

HERE = Path(__file__).parent


def server(port):
    import uvicorn
    from sqlalchemy import event

    from backend.core import engine
    from backend.main import app

    assert engine.url.database == "ais_c3_astra_test" and engine.url.host == "127.0.0.1"
    counter = contextvars.ContextVar("benchmark_sql", default=None)

    @event.listens_for(engine, "before_cursor_execute")
    def count(*args):
        value = counter.get()
        if value is not None:
            value[0] += 1

    @app.middleware("http")
    async def query_count(request, next_handler):
        value = [0]
        token = counter.set(value)
        try:
            response = await next_handler(request)
            response.headers["X-C3-SQL-Statements"] = str(value[0])
            response.headers["X-C3-Server-PID"] = str(os.getpid())
            return response
        finally:
            counter.reset(token)

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="error", access_log=False)


def memory(pid):
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("faults", wintypes.DWORD),
            ("peak", ctypes.c_size_t),
            ("working", ctypes.c_size_t),
            ("poolpeak", ctypes.c_size_t),
            ("pool", ctypes.c_size_t),
            ("nonpeak", ctypes.c_size_t),
            ("non", ctypes.c_size_t),
            ("page", ctypes.c_size_t),
            ("pagepeak", ctypes.c_size_t),
        ]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.GetProcessTimes.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
    p = ctypes.WinDLL("psapi", use_last_error=True)
    p.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    handle = k.OpenProcess(0x410, False, pid)
    assert handle
    try:
        stats = Counters()
        stats.cb = ctypes.sizeof(stats)
        assert p.GetProcessMemoryInfo(handle, ctypes.byref(stats), stats.cb)
        times = [wintypes.FILETIME() for _ in range(4)]
        assert k.GetProcessTimes(handle, *(ctypes.byref(t) for t in times))
        cpu = sum((t.dwHighDateTime << 32) + t.dwLowDateTime for t in times[2:]) / 10000
        return {"rss": stats.working, "peak_rss": stats.peak, "cpu_ms": cpu}
    finally:
        k.CloseHandle(handle)


def main():
    from backend.core import engine, issue

    assert engine.url.database == "ais_c3_astra_test" and engine.url.host == "127.0.0.1"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    org = uuid4().hex
    actor, akey = issue(org, "agent", ["sync"])
    _, mkey = issue(org, "manager", ["sync"])
    env = dict(os.environ, AIS_RATE_KEY_PER_SECOND="10000", AIS_RATE_ORG_PER_SECOND="10000")
    out = Path(".local/c3-astra") / ("http-" + uuid4().hex + ".log")
    with out.open("wb") as stream:
        process = subprocess.Popen(
            [sys.executable, __file__, "serve", str(port)],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    start = time.perf_counter_ns()
    rows = []
    worker_pid = process.pid
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=20
        ) as client:
            for _ in range(150):
                if process.poll() is not None:
                    raise RuntimeError("local API exited")
                try:
                    response = client.get("/v1/health")
                    if response.status_code == 200:
                        worker_pid = int(response.headers["X-C3-Server-PID"])
                        break
                except httpx.ConnectError:
                    time.sleep(0.02)
            else:
                raise RuntimeError("local API startup timeout")
            startup = (time.perf_counter_ns() - start) / 1e6
            workspace = (
                client.post(
                    "/v1/sync",
                    headers={"X-API-Key": mkey},
                    json={"op": "create_workspace", "request_id": uuid4().hex, "members": [actor]},
                )
                .raise_for_status()
                .json()["workspace"]
            )

            def reserve(size):
                before = time.perf_counter_ns()
                response = client.post(
                    "/v1/sync",
                    headers={"X-API-Key": akey},
                    json={
                        "op": "reserve",
                        "workspace": workspace,
                        "request_id": uuid4().hex,
                        "resources": [uuid4().hex for _ in range(size)],
                    },
                )
                result = response.raise_for_status().json()
                assert len(result["held"]) == size
                return {
                    "ms": (time.perf_counter_ns() - before) / 1e6,
                    "sql": int(response.headers["X-C3-SQL-Statements"]),
                    "bytes": len(response.content),
                }

            reserve(32)
            before = memory(worker_pid)
            for n in (1, 8, 32):
                observations = [reserve(n) for _ in range(30)]
                values = sorted(x["ms"] for x in observations)
                rows.append(
                    {
                        "size": n,
                        "observations": observations,
                        "p50": median(values),
                        "p95": values[28],
                        "maximum": values[-1],
                        "per_second": 30000 / sum(values),
                    }
                )
            parallel = {}
            for n in (2, 8, 16, 32):
                with ThreadPoolExecutor(n) as pool:
                    t = time.perf_counter_ns()
                    observations = list(pool.map(reserve, [32] * n))
                    duration = (time.perf_counter_ns() - t) / 1e6
                parallel[n] = {
                    "elapsed_ms": duration,
                    "requests": n,
                    "requests_s": n * 1000 / duration,
                    "observations": observations,
                }
            after = memory(worker_pid)
        result = {
            "transport": "real loopback HTTP",
            "scope": "Sync full API",
            "startup_ms": startup,
            "sequential": rows,
            "concurrent": parallel,
            "memory_before": before,
            "memory_after": after,
            "server_cpu_ms": after["cpu_ms"] - before["cpu_ms"],
            "rate_config": "10000 per key and org per second",
            "samples_include": "API identity, quota, metering, SQL, response JSON, network; warm server",
        }
        with (HERE / (sys.argv[1] + ".json")).open("x") as f:
            json.dump(result, f, indent=2)
        print([(r["size"], round(r["p50"], 2), round(r["p95"], 2)) for r in rows])
    finally:
        process.terminate()
        process.wait(timeout=10)


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        server(int(sys.argv[2]))
    else:
        main()
