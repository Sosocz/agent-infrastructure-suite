"""Run realistic local AIS product journeys with the SDK installed under test."""

import json
import sys
import tempfile
from base64 import b64encode
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from time import perf_counter_ns, process_time_ns

import httpx
from ais_client import APIError, Client
from ais_client.web_monitor import WebMonitor


@contextmanager
def source():
    site = {"body": b'{"revision":1,"jobs":7}', "etag": '"first"', "served": 0}

    class Origin(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("If-None-Match") == site["etag"]:
                self.send_response(304)
                self.send_header("ETag", site["etag"])
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("ETag", site["etag"])
            self.send_header("Content-Length", str(len(site["body"])))
            self.end_headers()
            self.wfile.write(site["body"])
            site["served"] += len(site["body"])

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Origin) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/status", site
        finally:
            server.shutdown()
            thread.join(5)


def count_http(*clients):
    traffic = {"requests": 0, "request_bytes": 0, "response_bytes": 0}

    def measure(response):
        response.read()
        traffic["requests"] += 1
        traffic["request_bytes"] += len(response.request.content)
        traffic["response_bytes"] += len(response.content)

    for client in clients:
        client._http.event_hooks["response"].append(measure)
    return traffic


def web(api_url, manager_key, observer_id, observer_key, workdir):
    """Measure a real HTTP observation, bind it to a mission and reject a stale cache."""
    with (
        source() as (url, site),
        Client(api_url, manager_key) as manager,
        Client(api_url, observer_key) as observer,
    ):
        traffic = count_http(manager, observer)
        start_cpu, start = process_time_ns(), perf_counter_ns()
        feed = manager.signal.register_feed({"request_id": "site", "publisher": observer_id})["id"]
        monitor = WebMonitor(
            observer,
            feed=feed,
            fact="site-revision",
            url=url,
            state_path=workdir / "web-monitor.json",
            allow_loopback_http=True,
        )
        first = monitor.poll()
        assert first["validation"] == "full"
        digest = first["digest"]
        assert monitor.poll()["validation"] == "strong_etag"
        claims = {"usable": {"supports": [["site-revision"]]}}
        conclusion = manager.signal.recheck(feed, claims)
        assert conclusion["claims"]["usable"] == "supported"
        origin = httpx.get(url, trust_env=False)
        origin.raise_for_status()
        assert sha256(origin.content).hexdigest() == digest
        cached = manager.publish_cached_artifact(
            {
                "feed": feed,
                "fact": "site-revision",
                "artifact_sha256": digest,
                "content_b64": b64encode(origin.content).decode(),
            }
        )
        pair = {"id": cached["id"], "artifact_sha256": digest}
        receipt = manager.check_cached_artifacts([pair])["items"][0]
        assert receipt["validated_seq"] > first["seq"]
        prepared = manager.create_mission(
            {"name": "Reviewed source snapshot", "items": {"site-revision": 1}},
            {"output_format": "json", "maximum_cost_micros": 0},
        )
        job = prepared["id"]
        manager.budget(job, 0)
        evidence = {
            "job_id": job,
            "event_id": "snapshot-" + digest[:20],
            "data": {
                "items": [
                    {
                        "item": "site-revision",
                        "status": "success",
                        "sha256": digest,
                        "format": "json",
                    }
                ],
                "charges": [
                    {
                        "charge_id": "local-fetch",
                        "category": "tool",
                        "attempt": "one",
                        "outcome": "success",
                        "basis": "billed",
                        "amount_micros": 0,
                    }
                ],
            },
        }
        observer.record(evidence)
        assert observer.record(evidence)["duplicate"]
        manager.close_job(job)
        costs = manager.costs(job)
        assert costs["total_micros"] == 0 and not costs["over_budget"]
        assert manager.report(job)["valid"]
        site.update(body=b'{"revision":2,"jobs":8}', etag='"second"')
        assert monitor.poll()["digest"] != digest
        try:
            manager.check_cached_artifacts([pair])
        except APIError as error:
            assert error.status == 409 and error.code == "artifact_source_changed"
        else:
            raise AssertionError("Cache accepted an obsolete digest")
        assert manager.report(job)[
            "valid"
        ]  # Historical contract still refers to the first snapshot.
        return traffic | {
            "latency_ms": (perf_counter_ns() - start) / 1e6,
            "process_cpu_ms": (process_time_ns() - start_cpu) / 1e6,
            "source_body_bytes": site["served"],
            "external_cost_micros_eur": costs["total_micros"],
            "contract_valid": True,
            "stale_cache_rejected": True,
        }


def team(api_url, manager_key, agents, workdir):
    """Apply a topology plan to the holders of exchanged reservations, then fence rights."""
    del workdir  # The same entry point also supports the file-based web journey.
    from datetime import UTC, datetime, timedelta

    ids, keys = zip(*[(r["id"], r["key"]) for r in agents], strict=True)
    with (
        Client(api_url, manager_key) as manager,
        Client(api_url, keys[0]) as a,
        Client(api_url, keys[1]) as b,
    ):
        traffic = count_http(manager, a, b)
        start_cpu, start = process_time_ns(), perf_counter_ns()
        workspace = manager.sync("create_workspace", request_id="team-ws", members=list(ids))[
            "workspace"
        ]
        for caller, resource, want in ((a, "review", "code"), (b, "code", "review")):
            lease = caller.sync(
                "reserve", request_id="hold", workspace=workspace, resources=[resource]
            )
            caller.publish_resource_offer(
                workspace,
                {
                    "request_id": "bid",
                    "resource": resource,
                    "epoch": lease["held"][0]["epoch"],
                    "wants": [want],
                },
            )
        cycle = a.discover_exchange_cycle(workspace)["cycles"][0]["id"]
        assert not a.accept_exchange(workspace, cycle)["settled"]
        assert b.accept_exchange(workspace, cycle)["settled"]
        observed = manager.reservation_flow(workspace, ["code", "review"])["flows"]
        owners = {r["resource"]: r["holder"] for r in observed}
        assert owners == {"code": ids[0], "review": ids[1]} and all(
            r["epoch"] == 2 for r in observed
        )
        topology = manager.solve_topology(
            {
                "request_id": "team-plan",
                "deadline": 12,
                "budget": 4,
                "tasks": {
                    "code": {
                        "parents": [],
                        "options": {owners["code"]: {"duration": 3, "cost": 2}},
                    },
                    "review": {
                        "parents": ["code"],
                        "options": {owners["review"]: {"duration": 2, "cost": 1}},
                    },
                },
            }
        )["result"]
        schedule = topology["schedule"]
        assert schedule["review"]["start"] >= schedule["code"]["end"]
        assert topology["total_cost"] == 3
        manager.set_attention_policy(
            {"workspace": workspace, "budget": 1, "interval_seconds": 3600}
        )
        until = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        recipient = manager.capabilities()["key_id"]
        aid = a.request_attention(
            {
                "request_id": "plan-ready",
                "workspace": workspace,
                "recipient": recipient,
                "priority": 2,
                "cost": 1,
                "deadline": until,
                "text": "Review the proposed schedule",
            }
        )["id"]
        attention = manager.drain_attention(workspace)
        assert attention["delivered"] == [aid] and not attention["approval_granted"]
        tree = manager.create_flow_tree(
            {
                "request_id": "team-flow",
                "flow": "root",
                "rights": ["inspect"],
                "budget": 4,
                "deadline": until,
            }
        )["tree"]
        manager.flow_operation(
            tree,
            {
                "op": "spawn",
                "parent": "root",
                "child": "code",
                "epoch": 1,
                "holder": schedule["code"]["agent"],
                "rights": ["inspect"],
                "budget": 3,
            },
        )
        a.flow_operation(
            tree,
            {
                "op": "spawn",
                "parent": "code",
                "child": "review",
                "epoch": 1,
                "holder": schedule["review"]["agent"],
                "rights": ["inspect"],
                "budget": 1,
            },
        )
        effect = {
            "op": "effect",
            "flow": "review",
            "key": "inspect-plan",
            "epoch": 1,
            "right": "inspect",
            "cost": 1,
            "payload_sha256": sha256(json.dumps(schedule, sort_keys=True).encode()).hexdigest(),
        }
        b.flow_operation(tree, effect)
        manager.flow_operation(
            tree, {"op": "revoke", "flow": "code", "via": "root", "epoch": 1, "rights": ["inspect"]}
        )
        try:
            b.flow_operation(tree, effect | {"key": "inspect-after-revocation"})
        except APIError as error:
            assert error.status == 403 and error.code == "right_not_held"
        else:
            raise AssertionError("A revoked right allowed a new effect")
        assert b.flow_operation(tree, effect)["replayed"]
        view = manager.flow_tree(tree)
        assert view["effects"] == 1 and not view["flows"]["review"]["rights"]
        assert manager.reservation_flow(workspace, ["code", "review"])["flows"] == observed
        return traffic | {
            "latency_ms": (perf_counter_ns() - start) / 1e6,
            "process_cpu_ms": (process_time_ns() - start_cpu) / 1e6,
            "leases_exchanged": len(observed),
            "makespan_units": topology["makespan"],
            "workflow_budget_units": topology["total_cost"],
            "external_cost_micros_eur": 0,
            "attention_delivered": len(attention["delivered"]),
            "effects": view["effects"],
            "cascade_revocation_enforced": True,
        }


if __name__ == "__main__":
    config = json.load(sys.stdin)
    journey = {"web": web, "team": team}[config.pop("journey", "web")]
    with tempfile.TemporaryDirectory(prefix="ais-journey-") as workdir:
        print(json.dumps(journey(**config, workdir=Path(workdir))))
