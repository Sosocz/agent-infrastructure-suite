"""MCP server: protocol handshake, tool catalogue and real tool calls against the API."""

import io
import json
import subprocess
import sys
from uuid import uuid4

from ais_client import Client, mcp

from tests.api.test_sdk_products import URL, Bridge, transport  # noqa: F401


def rpc(client, method, params=None, rid=1):
    return mcp.handle(
        client, {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}
    )


def test_mcp_session(transport, db):  # noqa: F811
    from backend.core import issue

    _, key = issue("mcp-" + uuid4().hex[:12], "manager")
    with Client(URL, key, transport=transport) as client:
        init = rpc(
            client,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "t", "version": "1"},
            },
        )
        assert init["result"]["protocolVersion"] == "2025-06-18"
        assert (
            rpc(client, "initialize", {"protocolVersion": "1999-01-01"})["result"][
                "protocolVersion"
            ]
            == mcp.PROTOCOLS[0]
        )
        assert mcp.handle(client, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
        tools = rpc(client, "tools/list")["result"]["tools"]
        shown = {t["name"] for t in tools}
        assert len(shown) >= 20
        assert {"ais_create_job", "ais_prepare_audit", "ais_export_transfer"} <= shown
        assert not shown.intersection(
            mcp.ASSURANCE_ROLES.keys()
            | mcp.SYNC_ROLES.keys()
            | {"ais_record_event", "ais_topology_solve", "ais_independence_analyze"}
        )
        assert all(t["inputSchema"]["type"] == "object" and t["description"] for t in tools)

        def call(name, **arguments):
            out = rpc(client, "tools/call", {"name": name, "arguments": arguments})["result"]
            return out, json.loads(out["content"][0]["text"]) if not out["isError"] else out[
                "content"
            ][0]["text"]

        _, combined = call("ais_create_job", items={"a": 1}, contract={"minimum_coverage": "1"})
        _, report = call("ais_contract_report", job_id=combined["id"])
        assert report["rules"]["minimum_coverage"] == "1"
        assert call("ais_replay_job", job_id=combined["id"])[0]["isError"]
        call("ais_close_job", job_id=combined["id"])
        _, replay = call("ais_replay_job", job_id=combined["id"])
        assert replay == client.replay(combined["id"])
        assert replay["matches"] and replay["decision_matches"]
        for invalid in ([1], {"name": []}, {"name": "ais_create_job", "arguments": "wrong"}):
            assert rpc(client, "tools/call", invalid)["error"]["code"] == -32602
        _, job = call("ais_create_job", items={f"i{n}": 1 for n in range(40)})
        call(
            "ais_create_contract",
            job_id=job["id"],
            minimum_coverage="0.9",
            certification={"mode": "statistical", "risk_limit": "0.05"},
        )
        out, status = call("ais_audit_status", job_id=job["id"], unit_cost_micros=100)
        assert (
            out["structuredContent"]["state"] == "not_started"
            and status["plan"]["exhaustive"]["checks"] == 40
        )
        _, failure = call(
            "ais_record_failure", task="t", environment="linux", model="m", method="ocr", cause="c"
        )
        _, listed = call("ais_list", product="failures")
        assert listed["items"][0]["id"] == failure["id"]
        out, text = call("ais_contract_report", job_id="missing-job")
        assert out["isError"] and text == "AIS error 404: not_found"
        out, text = call(
            "ais_register_dataset", content_b64="!!", source="s", license="l", personal_data=False
        )
        assert out["isError"] and text.startswith("invalid arguments")
        assert rpc(client, "tools/call", {"name": "nope"})["error"]["code"] == -32602
        assert rpc(client, "resources/list")["error"]["code"] == -32601

        stdin = io.StringIO('{"jsonrpc":"2.0","id":7,"method":"ping"}\nnot json\n')
        stdout = io.StringIO()
        mcp.serve(client, stdin, stdout)
        replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
        assert (
            replies[0] == {"jsonrpc": "2.0", "id": 7, "result": {}}
            and replies[1]["error"]["code"] == -32700
        )
        assert key not in stdout.getvalue()


def test_scope_and_sync(transport):  # noqa: F811
    from backend.core import issue, revoke

    org = uuid4().hex
    _, manager = issue(org, "manager", ["sync"])
    kid, key = issue(org, "agent", ["sync"])
    with Client(URL, manager, transport=transport) as m, Client(URL, key, transport=transport) as a:

        def names(c):
            return {t["name"] for t in rpc(c, "tools/list")["result"]["tools"]}

        def call(c, op, **args):
            return rpc(c, "tools/call", {"name": "ais_sync_" + op, "arguments": args})["result"]

        assert names(a) == {
            "ais_sync_" + s
            for s in (
                "reserve",
                "release",
                "claim_task",
                "heartbeat",
                "release_task",
                "ack",
                "presence",
                "submit_result",
                "request_review",
                "read_messages",
                "send_message",
                "task_status",
                "inbox",
                "members",
                "tasks",
                "reservations",
                "inspect_lifecycle",
                "inspect_resource_inventory",
                "resolve_agent",
                "register_capability",
                "resolve_capability",
                "find_agent",
                "find_capability",
                "reservation_flow",
                "observation_status",
                "collect_observation",
                "request_attention",
                "use_preview_grant",
                "publish_resource_offer",
                "withdraw_resource_offer",
                "discover_exchange_cycle",
                "accept_exchange",
                "verify_exchange_completion",
                "flow_create",
                "flow_op",
                "flow_tree",
            )
        }
        assert "ais_sync_claim_task" not in names(m)
        assert call(a, "create_workspace", request_id="bad", members=[])["isError"]
        ws = call(m, "create_workspace", request_id="w", members=[kid])["structuredContent"][
            "workspace"
        ]
        opts = {"workspace": ws, "resources": ["file"]}
        assert (
            call(a, "reserve", request_id="lock", **opts)["structuredContent"]["held"][0]["epoch"]
            == 1
        )
        assert call(a, "release", request_id="old", **opts)["isError"]
        assert not call(a, "release", request_id="free", epochs={"file": 1}, **opts)["isError"]
        task = {"workspace": ws, "task": "t"}
        assert not call(m, "add_task", request_id="add", **task, input_sha256="b" * 64)["isError"]
        assert (
            call(a, "claim_task", request_id="c", **task, revision=1)["structuredContent"]["epoch"]
            == 1
        )
        assert call(m, "task_status", **task)["structuredContent"]["lease_active"]
        # T76 read tools reach the real Sync routes.
        assert call(a, "tasks", workspace=ws)["structuredContent"]["tasks"][0]["owner"] == kid
        assert call(a, "reservations", workspace=ws)["structuredContent"]["reservations"] == []
        assert not call(a, "members", workspace=ws)["isError"]
        assert not call(a, "inbox", workspace=ws)["isError"]
        revoke(kid)
        assert rpc(a, "tools/list")["error"]["code"] == -32603
        assert call(a, "task_status", **task)["isError"]
    _, key = issue(org, "reader", ["transfers"])
    with Client(URL, key, transport=transport) as c:
        tools = rpc(c, "tools/list")["result"]["tools"]
        assert names(c) == {
            "ais_list",
            "ais_validate_transfer",
            "ais_get_transfer",
            "ais_pack_context",
        }
        listing = next(t for t in tools if t["name"] == "ais_list")
        assert listing["inputSchema"]["properties"]["product"]["enum"] == ["transfers"]
        assert rpc(c, "tools/call", {"name": "ais_list", "arguments": {"product": "datasets"}})[
            "result"
        ]["isError"]


def test_assurance_tools(transport):  # noqa: F811
    from backend.core import issue

    org = uuid4().hex
    for product in ("verify", "audit"):
        _, manager = issue(org, "manager", [product])
        kid, observer = issue(org, "observer", [product])
        with (
            Client(URL, manager, transport=transport) as m,
            Client(URL, observer, transport=transport) as o,
        ):
            prefix = "ais_" + product + "_"

            def call(client, op, args, prefix=prefix):
                out = rpc(client, "tools/call", {"name": prefix + op, "arguments": args})["result"]
                assert not out["isError"], out
                return out["structuredContent"]

            expected = {prefix + "observe"}
            if product == "verify":
                expected.add("ais_verify_runtime_observe")
            else:
                expected |= {
                    "ais_audit_pulse_record_verified_outcome",
                    "ais_audit_signal_publish",
                    "ais_audit_autonomy_observe",
                }
            assert {t["name"] for t in rpc(o, "tools/list")["result"]["tools"]} == expected
            manifest = {
                "criterion_sha256": "a" * 64,
                "revision": "r1",
                "artifacts": {"a": "b" * 64, "b": "c" * 64},
            }
            spec = {"observer": kid, "request_id": "prep"}
            if product == "verify":
                spec.update(manifest)
            else:
                spec.update(
                    consent=True,
                    campaign=manifest | {"family": "f", "budget": "0.05"},
                    risk_limit="0.05",
                    minimum_coverage="0.5",
                )
            job = call(m, "prepare", spec)
            args = {"job_id": job["id"]}
            if product == "audit":
                call(m, "start", args)
            call(
                o,
                "observe",
                {
                    "event": args
                    | {
                        "event_id": "e",
                        "scope": job["scope"],
                        "data": {
                            "items": [
                                {"item": k, "status": "success", "sha256": v}
                                for k, v in manifest["artifacts"].items()
                            ]
                        },
                    }
                },
            )
            assert not call(m, "status" if product == "verify" else "progress", args)["unresolved"]
            assert call(m, "finalize", args)["decision"] == "accept"


def test_transport_failure_is_redacted_and_server_stays_available():
    import httpx

    def fail(request):
        raise httpx.ReadTimeout("sensitive diagnostic")

    with Client(URL, "fixture", transport=httpx.MockTransport(fail)) as client:
        out = rpc(
            client, "tools/call", {"name": "ais_create_job", "arguments": {"items": {"a": 1}}}
        )
        assert out["result"]["isError"]
        assert "sensitive" not in str(out)
        assert rpc(client, "ping")["result"] == {}


def test_mcp_requires_configuration():
    import os
    from pathlib import Path

    sdk = str(Path(__file__).resolve().parents[2] / "sdk" / "python")
    env = {"PATH": "", "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), "PYTHONPATH": sdk}
    run = subprocess.run(
        [sys.executable, "-m", "ais_client.mcp"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert run.returncode == 2 and run.stdout == ""
