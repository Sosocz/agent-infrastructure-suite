"""Does FailureBank need an optimisation? Run inside the test image, on the pilot with its normal limits.

    DATABASE_URL=... python -m tests.pilot.failure_bank https://api.pilot.localhost [report.json]

Fixed before the first run. An optimisation is justified only if, with 100 000 records in one organization:
- a cohort report, a search or the statistics have a 95th percentile above 500 ms, or
- one organization asking as fast as its limits allow more than doubles the median answer of another customer.
One million is measured for information.
"""

import json
import multiprocessing as mp
import sys
import threading
import time
from uuid import uuid4

import httpx

FILL = """INSERT INTO resources(org, kind, id, body, created_at)
SELECT :org, 'trial', md5(:org || 't' || n), jsonb_build_object('group', 'g' || n % 10, 'failed', n % 7 = 0,
  'source', 'filler', 'attempt_id', 'a' || n, 'cohort', jsonb_build_object('method', 'm', 'task', 't',
  'model_version', 'v1', 'tools_version', 'v1', 'environment', 'e', 'protocol', 'p', 'period', '2026',
  'success_rule', 'r')), clock_timestamp() - make_interval(secs => n) FROM generate_series(1, :n) n"""
FAILURES = """INSERT INTO resources(org, kind, id, body, created_at)
SELECT :org, 'failure', md5(:org || 'f' || n), CAST(:body AS jsonb) || jsonb_build_object('task', 'connection reset while uploading part ' || n, 'cause', 'cause' || n % 40,
  'resolution', jsonb_build_object('method', 'm', 'sha256', repeat('a', 64)), 'attested_by', 'filler'),
  clock_timestamp() - make_interval(secs => n) FROM generate_series(1, :n) n"""


def measure(http, method, path, body=None, seconds=6, pace=0.15):
    times, statuses, end = [], set(), time.monotonic() + seconds
    while time.monotonic() < end or len(times) < 40:
        began = time.perf_counter()
        statuses.add(http.request(method, path, json=body).status_code)
        times.append((time.perf_counter() - began) * 1000)
        if len(times) >= 40 and time.monotonic() > end:
            break
        time.sleep(pace)
    times.sort()
    return {
        "n": len(times),
        "status": sorted(statuses),
        "ms_p50": round(times[len(times) // 2], 1),
        "ms_p95": round(times[int(len(times) * 0.95)], 1),
    }


def press(url, key, path, body, stop):
    """Another process, so that its work does not delay the clock of the customer measured here."""

    def run():
        with httpx.Client(base_url=url, headers={"X-API-Key": key}, timeout=60) as http:
            while not stop.is_set():
                http.request("POST" if body else "GET", path, json=body)
                time.sleep(0.02)

    pool = [threading.Thread(target=run) for _ in range(4)]
    for t in pool:
        t.start()
    for t in pool:
        t.join()


def main():
    from sqlalchemy import text

    from backend.core import engine, issue

    url = sys.argv[1] + "/v1/"
    connect = lambda key: httpx.Client(base_url=url, headers={"X-API-Key": key}, timeout=60)
    calm = connect(issue(uuid4().hex, "manager", ["coverage", "failures"])[1])
    environment = {"python": "py313", "os": "linux"}
    sample = {
        "task": "connection reset while uploading",
        "model": "v1",
        "method": "m",
        "environment": environment,
    }
    report = {}
    sizes = [int(x) for x in sys.argv[3:]] or [1_000, 10_000, 100_000, 1_000_000]
    for size in sizes:
        org = uuid4().hex
        keys = [issue(org, "manager", ["failures"])[1] for _ in range(4)]
        with engine.begin() as conn:
            conn.execute(text("UPDATE organizations SET plan='enterprise' WHERE id=:o"), {"o": org})
            conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": org})
            conn.execute(text(FILL), {"org": org, "n": size})
            if size <= 100_000:
                conn.execute(text(FAILURES), {"org": org, "n": size, "body": json.dumps(sample)})
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("ANALYZE resources"))
        big = connect(keys[0])
        row = {"cohort": measure(big, "GET", "failures/cohorts/g1")}
        if size <= 100_000:
            query = {"query": "connection reset", "environment": environment}
            row["search"] = measure(big, "POST", "failures/search", query)
            row["statistics"] = measure(big, "GET", "failures/statistics")
        if size == 100_000:
            alone = measure(calm, "GET", "jobs?limit=5")
            loads = {
                "light_route": (
                    "capabilities",
                    None,
                ),  # what the number of requests costs by itself
                "cohort": ("failures/cohorts/g1", None),
                "search": ("failures/search", query),
            }
            for route, (path, body) in loads.items():
                stop = mp.Event()
                pool = [mp.Process(target=press, args=(url, k, path, body, stop)) for k in keys]
                for p in pool:
                    p.start()
                time.sleep(2)
                row["neighbour_during_" + route] = measure(calm, "GET", "jobs?limit=5", seconds=8)
                stop.set()
                for p in pool:
                    p.join()
            row["neighbour_alone"] = alone
        report[size] = row
        print(size, json.dumps(row), flush=True)
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, indent=1)


if __name__ == "__main__":
    main()
