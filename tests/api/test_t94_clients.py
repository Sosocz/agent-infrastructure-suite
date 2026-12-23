"""The bricks of T92-T96 through each client: Python SDK, MCP tools and TypeScript SDK."""

import json
import shutil
import subprocess
from base64 import b64encode
from pathlib import Path
from time import time_ns

import pytest
from ais_client import APIError, context, mcp
from ais_client.federation import Issuer
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]
A, B = "a" * 64, "b" * 64


@pytest.fixture
def org(db):
    from uuid import uuid4

    from ais_client import Client

    from backend.core import issue
    from demos.loopback import local_server

    with local_server() as url:
        name, clients = uuid4().hex, {}
        for role in ("manager", "observer", "reader", "agent"):
            kid, key = issue(name, role, ("audit", "knowledge", "datasets", "transfers"))
            clients[role] = Client(url, key)
            clients[role].key_id, clients[role].key, clients[role].url = kid, key, url
        # Permits need a second person: the key that asked cannot approve.
        key = issue(name, "manager", ("audit",))[1]
        clients["approver"] = Client(url, key)
        clients["approver"].key = key
        yield clients
        for c in clients.values():
            c._http.close()


def tool(client, name, **arguments):
    out = mcp.call_tool(client, name, arguments)
    assert not out["isError"], out
    return out["structuredContent"]


def policy(org, name="p"):
    return {
        "request_id": name,
        "agent": org["agent"].key_id,
        "observer": org["observer"].key_id,
        "capability": "refund",
        "model_revision": "m1",
        "levels": [
            {"name": "small", "max_failure_ppm": 300_000, "max_loss": 10, "audit_ppm": 500_000}
        ],
        "risk_ppm": 100_000,
        "alarm_run": 100,
        "evidence_ttl_seconds": 3600,
    }


def test_mcp_and_python_share_one_web(org):
    manager, observer = org["manager"], org["observer"]
    feed = manager.signal.register_feed({"request_id": "f", "publisher": observer.key_id})["id"]
    say = {"fact": "stock", "observed_at": "2026-01-01T00:00:00Z", "ttl_seconds": 10**9}
    observer.signal.publish(feed, say | {"event_id": "1", "version": "v1", "present": True})
    web = tool(manager, "ais_audit_web_create", request_id="w", feeds=[feed])["id"]
    tool(
        manager,
        "ais_audit_web_publish",
        web=web,
        request_id="r",
        claim="ship",
        statement_sha256=A,
        supports=[[{"kind": "fact", "feed": feed, "fact": "stock", "version": "v1"}]],
    )
    read = tool(manager, "ais_audit_web_read", web=web, claim="ship")
    assert (read["status"], read["current"]) == ("supported", True)
    observer.signal.publish(
        feed,
        say | {"event_id": "2", "version": "v2", "previous_version": "v1", "present": True},
    )
    assert not manager.web.read(web, "ship")["current"]
    assert tool(manager, "ais_audit_web_refresh", web=web)["changed"] == ["ship"]
    notices = tool(manager, "ais_audit_web_notices", web=web)
    assert notices == manager.web.notices(web)
    tool(manager, "ais_audit_web_ack", web=web, cursor=notices["head"])
    assert manager.web.agenda(web, 10) == tool(manager, "ais_audit_web_agenda", web=web, budget=10)
    assert tool(manager, "ais_audit_web_history", web=web, claim="ship") == manager.web.history(
        web, "ship"
    )
    manager.web.withdraw(
        web, {"request_id": "x", "claim": "ship", "previous_revision": 1, "reason": "obsolete"}
    )


def test_an_agent_never_learns_the_audit_draw_nor_approves_itself(org):
    manager, observer = org["manager"], org["observer"]
    ladder = manager.autonomy.create(policy(org))["id"]
    names = {t["name"] for t in mcp.describe(manager)}
    assert "ais_audit_autonomy_request_permit" in names
    human_only = ("approve", "create", "reset")
    assert not names & {"ais_audit_autonomy_" + x for x in human_only}
    assert not {n for n in names if "federation" in n and ("trust" in n or "state" in n)}
    ask = {"request_id": "1", "action_sha256": A, "loss": 5, "reversible": True}
    permit = tool(manager, "ais_audit_autonomy_request_permit", ladder=ladder, **ask)
    assert '"audited"' not in json.dumps(permit)
    assert "audited" in manager.autonomy.request_permit(ladder, ask)
    with pytest.raises(APIError, match="distinct_approver_required"):
        manager.autonomy.approve(ladder, permit["id"])
    org["approver"].autonomy.approve(ladder, permit["id"])
    done = tool(
        manager,
        "ais_audit_autonomy_redeem",
        ladder=ladder,
        permit=permit["id"],
        action_sha256=A,
    )
    assert '"audited"' not in json.dumps(done)
    tool(
        observer,
        "ais_audit_autonomy_observe",
        ladder=ladder,
        permit=permit["id"],
        outcome="success",
        evidence_sha256=B,
    )
    assert '"audited"' not in json.dumps(tool(manager, "ais_audit_autonomy_status", ladder=ladder))
    listed = tool(manager, "ais_audit_autonomy_permits", ladder=ladder)
    assert len(listed["permits"]) == 1 and '"audited"' not in json.dumps(listed)
    manager.autonomy.reset(ladder, "m2", "new_model")


def test_federation_privacy_and_context_tools(org):
    manager, reader = org["manager"], org["reader"]
    who = Issuer(Ed25519PrivateKey.generate())
    manager.federation.trust(
        {"public_key": who.root_key, "namespaces": ["x/"], "max_silence_seconds": 60}
    )
    entry = who.claim("x/1", A, schema="s", license="MIT", ttl_seconds=60)
    assert tool(manager, "ais_federation_append", entries=[entry])["accepted"] == 1
    assert tool(reader, "ais_federation_resolve", subject="x/1")["content_sha256"] == A
    assert tool(reader, "ais_federation_heads")["heads"][0]["head_seq"] == 1
    assert tool(reader, "ais_federation_entries", issuer=who.id)["entries"] == [entry]

    data = manager.datasets.register(b"rows", source="s", license="MIT", personal_data=True)["id"]
    manager.datasets.set_privacy_budget(data, 1000, "person")
    spec = {"request_id": "1", "rho_micro": 600, "sensitivity_squared": 1, "statistics": {"n": 9}}
    first = tool(manager, "ais_release_statistics", dataset=data, **spec)
    assert manager.datasets.release_statistics(data, spec) == first
    assert tool(reader, "ais_privacy_budget", dataset=data)["remaining_rho_micro"] == 400

    packed = tool(
        manager,
        "ais_pack_context",
        question="refund limit",
        passages={"a": "weather", "b": "The refund limit is 40."},
        budget_bytes=30,
    )
    assert [k["id"] for k in packed["kept"]] == ["b"]
    assert packed["kept"][0]["text"].encode() == b"The refund limit is 40."


def test_typescript_client_on_the_same_server(org):
    dist = ROOT / "sdk/typescript/dist/index.js"
    if not (node := shutil.which("node")) or not dist.exists():
        pytest.skip("node or the built TypeScript SDK is missing")
    who = Issuer(Ed25519PrivateKey.generate())
    now = time_ns() // 1000
    payload = {
        "url": org["manager"].url,
        "key": org["manager"].key,
        "approver": org["approver"].key,
        "observer": org["observer"].key_id,
        "publicKey": who.root_key,
        "entry": who.claim("x/1", A, schema="s", license="MIT", ttl_seconds=60, at_us=now),
        "policy": policy(org, "ts"),
        "content": b64encode(b"rows").decode(),
    }
    script = f"""
import {{Client}} from {json.dumps(dist.as_uri())};
import assert from "node:assert/strict";
const p = JSON.parse(process.argv[1]);
const c = new Client(p.url, p.key);
await c.federation.trust({{public_key:p.publicKey,namespaces:["x/"],max_silence_seconds:60}});
assert.equal((await c.federation.append([p.entry])).accepted, 1);
assert.equal((await c.federation.resolve("x/1")).status, "agreed");
const feed = await c.signal.registerFeed({{request_id:"ts",publisher:p.observer}});
const web = await c.web.create("ts",[feed.id]);
await c.web.publish(web.id,{{request_id:"r",claim:"q",statement_sha256:"{A}",
  supports:[[{{kind:"fact",feed:feed.id,fact:"f",match:"any"}}]]}});
assert.equal((await c.web.read(web.id,"q")).status, "recheck");
const ladder = await c.autonomy.create(p.policy);
const permit = await c.autonomy.requestPermit(ladder.id,
  {{request_id:"1",action_sha256:"{A}",loss:1,reversible:true}});
assert.equal(permit.mode, "supervised");
await assert.rejects(c.autonomy.approve(ladder.id, permit.id), {{status:403}});
await new Client(p.url, p.approver).autonomy.approve(ladder.id, permit.id);
await c.autonomy.redeem(ladder.id, permit.id, "{A}");
const d = await c.datasets.register(Buffer.from(p.content,"base64"),
  {{source:"s",license:"MIT",personal_data:true}});
await c.datasets.setPrivacyBudget(d.id, 100, "person");
await c.datasets.releaseStatistics(d.id,
  {{request_id:"1",rho_micro:100,sensitivity_squared:1,statistics:{{n:5}}}});
await assert.rejects(c.datasets.releaseStatistics(d.id,
  {{request_id:"2",rho_micro:1,sensitivity_squared:1,statistics:{{n:5}}}}), {{status:409}});
"""
    out = subprocess.run(
        [node, "--input-type=module", "-e", script, json.dumps(payload)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert out.returncode == 0, out.stderr


def test_context_pack_contract():
    passages = {"a": "alpha beta", "copy": "alpha beta", "c": "gamma", "d": "alpha " * 50}
    out = context.pack("Alpha betas delta", passages, 30, required=("c",))
    assert [k["id"] for k in out["kept"]] == ["a", "c"]
    assert {o["id"] for o in out["omitted"]} == {"copy", "d"}
    assert out["bytes"] == 15 and out["missing_terms"] == ["delta"]
    assert context.pack("zzz", passages, 1000)["kept"] == []
    ranked = dict.fromkeys(passages, 0.1) | {"c": 0.9}
    assert context.pack("Alpha", passages, 6, relevance=ranked)["kept"][0]["id"] == "c"
    with pytest.raises(ValueError):
        context.pack("Alpha", passages, 6, relevance={"c": 1.0})
    for bad in ({"budget_bytes": -1}, {"budget_bytes": 2, "required": ("c",)}):
        with pytest.raises(ValueError):
            context.pack("q", passages, **bad)
    with pytest.raises(ValueError):
        context.pack("q", passages, 10, required=("unknown",))
