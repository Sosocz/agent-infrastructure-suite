"""Compare full-document and normalized Signal with identical legacy feed histories.

Run unchanged against either schema. Seed valid histories outside timing; all
measured publications, rechecks, pages and artifact validations use real REST.
"""

import argparse
import base64
import json
import os
import statistics
import time
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from sqlalchemy import event, text

from demos.loopback import local_server, test_database
from scripts.bench_flow_v2 import quantiles
from scripts.bench_t78 import rss


def relation_bytes(engine):
    with engine.connect() as conn:
        return {
            name: conn.execute(
                text("SELECT coalesce(pg_total_relation_size(to_regclass(:name)),0)"),
                {"name": name},
            ).scalar_one()
            for name in ("resources", "signal_events", "signal_latest", "signal_cursors")
        }


def seed(engine, org, feed, publisher, checksum, count):
    observed = (datetime.now(UTC) - timedelta(seconds=5)).isoformat().replace("+00:00", "Z")
    events = [
        {
            "event_id": f"seed-{i}",
            "fact": "page",
            "previous_version": None if i == 0 else checksum + f".{i - 1}",
            "version": checksum + f".{i}",
            "observed_at": observed,
            "ttl_seconds": 86400,
            "present": True,
            "coverage_complete": False,
            "invalidated": False,
            "seq": i + 1,
            "kind": "fact",
            "received_at_us": int(time.time() * 1_000_000),
            "publisher": publisher,
        }
        for i in range(count)
    ]
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        body = conn.execute(
            text("SELECT body FROM resources WHERE org=:org AND kind='signal_v1' AND id=:feed"),
            {"org": org, "feed": feed},
        ).scalar_one()
        body = {k: v for k, v in body.items() if k not in ("format", "head")}
        body.update(events=events, cursors={})
        conn.execute(
            text("""UPDATE resources SET body=cast(:body AS jsonb)
            WHERE org=:org AND kind='signal_v1' AND id=:feed"""),
            {"org": org, "feed": feed, "body": json.dumps(body)},
        )
    return events[-1]["version"]


def run_case(engine, caller, publisher, org, publisher_id, count, repeats):
    feed = caller.signal.register_feed({"request_id": f"bench-{count}", "publisher": publisher_id})[
        "id"
    ]
    content = b"unchanged-artifact"
    checksum = sha256(content).hexdigest()
    previous = seed(engine, org, feed, publisher_id, checksum, count)
    artifact = caller.publish_cached_artifact(
        {
            "feed": feed,
            "fact": "page",
            "artifact_sha256": checksum,
            "content_b64": base64.b64encode(content).decode(),
        }
    )
    queries, network = 0, []

    def sql_query(*_):
        nonlocal queries
        queries += 1

    def wire(response):
        response.read()
        network.append((len(response.request.content), len(response.content)))

    caller._http.event_hooks["response"].append(wire)
    publisher._http.event_hooks["response"].append(wire)
    event.listen(engine, "before_cursor_execute", sql_query)
    samples = {}
    try:
        initial_storage = relation_bytes(engine)
        claims = {"usable": {"supports": [["page"]]}}
        for i in range(repeats + 1):
            seq = count + i + 1
            version = checksum + f".new{i}"
            publication = {
                "event_id": f"new-{i}",
                "fact": "page",
                "previous_version": previous,
                "version": version,
                "observed_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
                "ttl_seconds": 86400,
                "present": True,
            }

            def measure(label, function):
                network.clear()
                before = queries
                cpu = time.process_time_ns()
                start = time.perf_counter_ns()
                result = function()
                elapsed = (time.perf_counter_ns() - start) / 1e6
                cpu_ms = (time.process_time_ns() - cpu) / 1e6
                assert len(network) == 1
                samples.setdefault(label, []).append(
                    [elapsed, cpu_ms, queries - before, *network[0], rss()]
                )
                return result

            receipt = measure(
                "first_publish" if i == 0 else "publish",
                lambda publication=publication: publisher.signal.publish(feed, publication),
            )
            assert receipt["seq"] == seq
            previous = version
            if i == 0:
                # The first publish includes any lazy migration. All other samples
                # are steady-state measurements after this point.
                migrated_storage = relation_bytes(engine)
                continue
            page = measure(
                "page_5", lambda seq=seq: caller.signal.changes(feed, after=seq - 5, limit=5)
            )
            assert page["head"] == seq and page["events"][-1]["seq"] == seq
            conclusion = measure(
                "recheck_current", lambda seq=seq: caller.signal.recheck(feed, claims, at_seq=seq)
            )
            assert (
                conclusion["versions"]["page"] == previous
                and conclusion["claims"]["usable"] == "supported"
            )
            older = measure(
                "recheck_historical", lambda: caller.signal.recheck(feed, claims, at_seq=count // 2)
            )
            assert older["versions"]["page"] == checksum + f".{count // 2 - 1}"
            cached = measure(
                "cache_check",
                lambda: caller.check_cached_artifacts(
                    [{"id": artifact["id"], "artifact_sha256": checksum}]
                ),
            )
            assert cached["items"][0]["validated_seq"] == seq
    finally:
        event.remove(engine, "before_cursor_execute", sql_query)
        caller._http.event_hooks["response"].remove(wire)
        publisher._http.event_hooks["response"].remove(wire)
    result = {
        "seed_events": count,
        "final_head": count + repeats + 1,
        "physical_relation_bytes_before": initial_storage,
        "physical_relation_bytes_after_first_publish": migrated_storage,
        "physical_relation_bytes_after": relation_bytes(engine),
        "metrics": {},
    }
    for label, rows in samples.items():
        result["metrics"][label] = {
            "n": len(rows),
            "latency_ms": quantiles([r[0] for r in rows]),
            "mean_cpu_ms": statistics.mean(r[1] for r in rows),
            "mean_sql": statistics.mean(r[2] for r in rows),
            "mean_request_body_bytes": statistics.mean(r[3] for r in rows),
            "mean_response_body_bytes": statistics.mean(r[4] for r in rows),
            "max_sampled_rss_bytes": max(r[5] for r in rows),
            "samples": rows,
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeats", type=int, default=30)
    args = parser.parse_args()
    if not 10 <= args.repeats <= 100:
        parser.error("repeats 10..100")
    test_database()
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")
    from ais_client import Client

    from backend.core import engine, issue, revoke

    org = uuid4().hex
    mid, manager = issue(org, "manager", ["audit"])
    pid, observer = issue(org, "observer", ["audit"])
    results = []
    try:
        with engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        with (
            local_server() as base,
            Client(base, manager) as caller,
            Client(base, observer) as publisher,
        ):
            for size in (64, 512, 1800):
                case = run_case(engine, caller, publisher, org, pid, size, args.repeats)
                results.append(case)
                print(
                    size,
                    {k: round(v["latency_ms"]["p50"], 2) for k, v in case["metrics"].items()},
                    flush=True,
                )
    finally:
        revoke(mid)
        revoke(pid)
    report = {
        "revision": revision,
        "scope": "real loopback REST, equivalent seeded legacy histories, "
        "first publication separate, sequential steady-state; physical relation sizes are "
        "whole dedicated database tables including indexes/TOAST; CPU/RSS Python process only",
        "external_spend": 0,
        "llm_tokens_consumed": 0,
        "cases": results,
    }
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)


if __name__ == "__main__":
    main()
