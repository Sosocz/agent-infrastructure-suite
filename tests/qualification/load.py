"""Load and endurance on a running API, with signed verification missions of several organizations.

    DATABASE_URL=... python -m tests.qualification.load http://127.0.0.1:8000 --rows 1000000 --out load.json

DATABASE_URL points to the same disposable database (role `suite`), for setup and for the final audit.

Pass or fail, fixed before the first run:
- no answer 5xx and no broken connection in any phase, overload included;
- every accepted mission is in the database, closed, exactly once, and in no other organization;
- during the endurance phase, connections to the database stay at or under 15 per API process.
Latency and throughput are reported without a threshold: no target was ever agreed.
"""

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import statistics
import threading
import time
from collections import Counter
from uuid import uuid4

import httpx

DIGEST = hashlib.sha256(b"artifact").hexdigest()


def prefill(engine, api, customers, rows):
    from sqlalchemy import text

    for org, manager, *_ in customers:
        job = {"name": "filler", "items": {"f": 1}}
        reply = httpx.post(api + "/v1/jobs", json=job, headers={"X-API-Key": manager})
        reply.raise_for_status()
        with engine.begin() as conn:
            conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": org})
            body = conn.scalar(text("SELECT body FROM resources WHERE kind='job' LIMIT 1"))
            conn.execute(
                text(
                    """INSERT INTO resources(org, kind, id, body, created_at)
                    SELECT :org, (ARRAY['job','failure','trial','dataset','verify_job'])[1 + n % 5],
                      md5(:org || n), CAST(:job AS jsonb) || jsonb_build_object('group',
                        'g' || n % 50, 'failed', n % 7 = 0, 'text', repeat(md5(n::text), 8)),
                      clock_timestamp() - make_interval(secs => n)
                    FROM generate_series(1, :rows) n"""
                ),
                {"org": org, "rows": rows // len(customers), "job": json.dumps(body)},
            )


def mission(client, customer, record):
    manager, observer, observer_id = customer

    def call(name, method, path, key, body=None):
        started = time.perf_counter()
        try:
            reply = client.request(method, "/v1/" + path, json=body, headers={"X-API-Key": key})
            status = reply.status_code
        except httpx.HTTPError as exc:
            reply, status = None, type(exc).__name__
        record.append((name, status, time.perf_counter() - started))
        return reply.json() if status == 200 else None

    request = uuid4().hex
    body = {
        "request_id": request,
        "revision": "v1",
        "observer": observer_id,
        "criterion_sha256": DIGEST,
        "artifacts": {"f": DIGEST},
        "critical": ["f"],
    }
    job = call("prepare", "POST", "verify/prepare", manager, body)
    if not job:
        return None
    proof = {"items": [{"item": "f", "status": "success", "sha256": DIGEST}]}
    event = {"job_id": job["id"], "scope": job["scope"], "event_id": request, "data": proof}
    call("observe", "POST", "verify/observe", observer, event)
    final = call("finalize", "POST", f"verify/{job['id']}/finalize", manager, {})
    signed = call("certificate", "POST", f"verify/{job['id']}/certificate", manager, {})
    if signed:
        call("check", "POST", f"verify/{job['id']}/check", manager, signed)
    call("list", "GET", "jobs?limit=50", manager)
    call("cohort", "GET", "failures/cohorts/g2", manager)
    call("mission", "GET", f"verify/{job['id']}/status", manager)
    return job["id"] if final and final["decision"] == "accept" else None


def worker(api, customers, threads, seconds, queue):
    record, accepted = [], []
    end = time.monotonic() + seconds

    def loop(n):
        with httpx.Client(base_url=api, timeout=60) as client:
            while time.monotonic() < end:
                org, *customer = customers[n % len(customers)]
                if ident := mission(client, customer, record):
                    accepted.append((org, ident))

    pool = [threading.Thread(target=loop, args=(n,)) for n in range(threads)]
    for t in pool:
        t.start()
    for t in pool:
        t.join()
    queue.put((record, accepted))


def phase(api, customers, users, seconds, processes=4):
    processes = min(processes, users)
    queue, started = mp.Queue(), time.monotonic()
    pool = []
    for i in range(processes):
        share = users // processes + (i < users % processes)
        rotated = customers[i * 5 % len(customers) :] + customers[: i * 5 % len(customers)]
        pool.append(mp.Process(target=worker, args=(api, rotated, share, seconds, queue)))
    for p in pool:
        p.start()
    results = [queue.get() for _ in pool]
    for p in pool:
        p.join()
    elapsed = time.monotonic() - started
    record = [r for rows, _ in results for r in rows]
    accepted = [a for _, rows in results for a in rows]
    times = sorted(r[2] * 1000 for r in record)
    routes = {}
    for name in {r[0] for r in record}:
        own = sorted(r[2] * 1000 for r in record if r[0] == name)
        routes[name] = [round(own[int(len(own) * q)], 1) for q in (0.5, 0.95, 0.99)]
    return {
        "users": users,
        "seconds": round(elapsed, 1),
        "requests": len(record),
        "requests_per_second": round(len(record) / elapsed, 1),
        "missions_per_second": round(len(accepted) / elapsed, 1),
        "status": {str(k): v for k, v in Counter(r[1] for r in record).items()},
        "ms_p50_p95_p99_max": [
            round(times[min(len(times) - 1, int(len(times) * q))], 1) for q in (0.5, 0.95, 0.99, 1)
        ],
        "routes_ms_p50_p95_p99": routes,
    }, accepted


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("api")
    parser.add_argument("--rows", type=int, default=0)
    parser.add_argument("--orgs", type=int, default=20)
    parser.add_argument("--users", default="1,8,32,128")
    parser.add_argument("--seconds", type=int, default=12)
    parser.add_argument("--soak", type=int, default=0, help="Endurance phase, in seconds")
    parser.add_argument("--api-processes", type=int, default=1)
    parser.add_argument("--out")
    args = parser.parse_args()
    from sqlalchemy import text

    from backend.core import engine, issue

    customers = []
    for _ in range(args.orgs):
        org = uuid4().hex
        manager = issue(org, "manager", ["verify", "coverage", "failures"])[1]
        observer_id, observer = issue(org, "observer", ["verify"])
        customers.append((org, manager, observer, observer_id))
    with engine.begin() as conn:
        conn.execute(text("UPDATE organizations SET plan='enterprise'"))
    started = time.monotonic()
    if args.rows:
        prefill(engine, args.api, customers, args.rows)
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("ANALYZE resources"))
    report = {"organizations": args.orgs, "rows_before": args.rows, "phases": []}
    print("filled", args.rows, f"{time.monotonic() - started:.0f}s", flush=True)
    accepted = []
    for users in map(int, args.users.split(",")):
        result, done = phase(args.api, customers, users, args.seconds)
        accepted += done
        report["phases"].append(result)
        print(json.dumps(result), flush=True)
    peak = []
    if args.soak:
        stop = threading.Event()

        def watch():
            while not stop.wait(2):
                with engine.connect() as conn:
                    peak.append(
                        conn.scalar(
                            text(
                                """SELECT count(*) - 1 FROM pg_stat_activity
                                WHERE datname = current_database() AND usename = 'suite'"""
                            )
                        )
                    )

        thread = threading.Thread(target=watch)
        thread.start()
        parts = []
        for _ in range(max(1, args.soak // 60)):
            result, done = phase(args.api, customers, 16, min(60, args.soak))
            accepted += done
            parts.append(result)
            print("soak", json.dumps(result), flush=True)
        stop.set()
        thread.join()
        report["soak"] = parts
        report["database_connections_max"] = max(peak)
        report["database_connections_median"] = statistics.median(peak)
    stored = Counter()
    for org, *_ in customers:
        with engine.begin() as conn:
            conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": org})
            own = {i for o, i in accepted if o == org}
            for ident, closed in conn.execute(
                text(
                    """SELECT id, body ? 'seal' FROM resources
                    WHERE kind='verify_job' AND id = ANY(:ids)"""
                ),
                {"ids": list({i for _, i in accepted})},
            ):
                stored["own" if ident in own else "foreign"] += 1
                stored["closed"] += bool(closed)
    report["audit"] = {"accepted": len(accepted), **stored}
    statuses = Counter()
    for item in report["phases"] + report.get("soak", []):
        statuses.update(item["status"])
    report["pass"] = {
        "no_server_error": all(s.isdigit() and int(s) < 500 for s in statuses),
        "nothing_lost_or_mixed": stored["own"] == len(accepted) == len(set(accepted))
        and stored["closed"] == len(accepted)
        and not stored["foreign"],
        "bounded_connections": not peak or max(peak) <= 15 * args.api_processes,
    }
    print(json.dumps({"audit": report["audit"], "pass": report["pass"], "status": statuses}))
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, indent=1)
    return not all(report["pass"].values())


if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    raise SystemExit(main())
