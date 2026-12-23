"""Fresh stdio MCP processes connected to the actual HTTP service and a PostgreSQL test DB."""

import json
import os
import subprocess
import sys
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from demos.loopback import local_server
from tests.independent.test_campaign import request


@pytest.fixture
def stdio(db):
    from backend.core import issue, revoke

    if db.url.host not in ("127.0.0.1", "localhost", "::1"):
        pytest.skip("Requires loopback database")
    org = uuid4().hex
    keys = {}
    with local_server() as base:

        def call(name, args, role="manager", error=False):
            if role not in keys:
                keys[role] = issue(org, role)
            env = {
                k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR"}
            }
            env.update(
                AIS_API_URL=base,
                AIS_API_KEY=keys[role][1],
                PYTHONPATH=str(Path("sdk/python").resolve()),
                PYTHONUTF8="1",
            )
            messages = [
                {
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "ais-local", "version": "1"},
                    },
                },
                {"method": "notifications/initialized"},
                {"id": 2, "method": "tools/call", "params": {"name": name, "arguments": args}},
            ]
            raw = "".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages)
            proc = subprocess.run(
                [sys.executable, "-m", "ais_client.mcp"],
                input=raw,
                env=env,
                text=True,
                capture_output=True,
                timeout=25,
                check=True,
            )
            init, result = map(json.loads, proc.stdout.splitlines())
            assert init["result"]["protocolVersion"] == "2025-06-18"
            assert "error" not in result, result.get("error")
            out = result["result"]
            assert out["isError"] is error
            if error:
                return out["content"][0]["text"]
            return json.loads(out["content"][0]["text"])

        call.org = org
        try:
            yield call
        finally:
            for kid, _ in keys.values():
                revoke(kid)


def test_audit_stdio(stdio):
    spec = request()
    policy = spec["contract"]["certification"]
    args = {
        "job": spec["job"],
        "minimum_coverage": "0.5",
        "risk_limit": policy["risk_limit"],
        "campaign": policy["campaign"],
    }
    stdio("ais_prepare_audit", args, error=True)
    args["consent"] = True
    stdio("ais_prepare_audit", args, role="agent", error=True)
    job = stdio("ais_prepare_audit", args)["id"]
    draw = stdio("ais_start_audit", {"job_id": job})
    assert draw["campaign"]["remaining"] == "0.025"
    assert draw["risk_scope"] == "campaign"
    assert sorted(draw["next_items"]) == ["a", "b"]
    event = {
        "event": {
            "job_id": job,
            "event_id": "proof",
            "data": {
                "items": [
                    {"item": k, "status": "success", "sha256": v}
                    for k, v in policy["campaign"]["artifacts"].items()
                ]
            },
        }
    }
    stdio("ais_record_event", event, error=True)
    stdio("ais_record_event", event, role="observer")
    stdio("ais_close_job", {"job_id": job})
    assert stdio("ais_contract_report", {"job_id": job})["decision"] == "accept"


def test_transfer_stdio_rechecks_bytes_and_dependencies(stdio):
    version = dict.fromkeys(
        ["inputs", "code", "tool", "rule", "parameters", "configuration"], "1" * 64
    )
    version.update(deterministic=True, parents={})
    digest = sha256(b"result").hexdigest()
    versions = {"a": version, "b": {**version, "parents": {"a": digest}}}
    manifest = {
        "goal": "demo",
        "dependencies": {"a": [], "b": ["a"], "c": ["b"]},
        "completed": ["a", "b"],
        "artifacts": {"a": digest, "b": digest},
        "versions": versions,
    }
    b64 = b64encode(b"result").decode()
    stdio("ais_import_transfer", {"manifest": manifest, "content_b64": {"b": "!!!"}}, error=True)
    restored = stdio("ais_import_transfer", {"manifest": manifest, "content_b64": {"b": b64}})
    assert restored["reusable"] == []
    args = {
        "transfer_id": restored["id"],
        "current": versions,
        "authorized": ["a", "b"],
        "content_b64": {"a": b64, "b": b64},
    }
    assert stdio("ais_revalidate_transfer", args)["reusable"] == ["a", "b"]
    args["content_b64"]["a"] = b64encode(b"changed").decode()
    changed = stdio("ais_revalidate_transfer", args)
    assert changed["revalidate"] == ["a", "b", "c"]  # includes the unfinished descendant
    assert changed["plan"]["ready"] == ["a"]
    assert changed["reusable"] == []
    args["content_b64"]["a"] = b64
    version["rule"] = "2" * 64
    assert stdio("ais_revalidate_transfer", args)["reusable"] == []
