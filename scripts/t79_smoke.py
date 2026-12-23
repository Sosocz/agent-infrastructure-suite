"""T79 qualification of the shipped SDKs and Flow v1 upgrade under the runtime role."""

import json

from scripts import t75_pilot as pilot
from tests.api.test_t77_pulse_trial import protocol
from tests.api.test_t82_typescript import NODE
from tests.test_preview_engine import model

versions = ("T78", "T79")

LEGACY_FLOW = """
import json, sys
from datetime import datetime, timedelta, timezone
from ais_client import Client
c = json.load(sys.stdin)
with Client(c["base"], c["manager"]) as m:
    tree = m.create_flow_tree({
        "request_id": "t78-flow", "flow": "root", "rights": ["inspect"],
        "budget": 3, "deadline": (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat(),
    })["tree"]
    op = {"op": "effect", "flow": "root", "epoch": 1, "key": "persisted",
          "right": "inspect", "cost": 1, "payload_sha256": "c" * 64}
    receipt = m.flow_operation(tree, op)
    print(json.dumps({"tree": tree, "op": op, "receipt": receipt, "snapshot": m.flow_tree(tree)}))
"""

PREPARE = """
import json, sys
from ais_client import Client
c = json.load(sys.stdin)
with Client(c["base"], c["manager"]) as m:
    ws = m.sync("create_workspace", request_id="pilot-ws", members=[c["user"]])["workspace"]
    preview = m.preview(c["scenario"] | {"request_id": "pilot-preview"})["id"]
    trial = m.pulse.freeze_trial(c["protocol"])["id"]
    m.set_attention_policy({"workspace": ws, "budget": 1, "interval_seconds": 3600})
print(json.dumps({"ws": ws, "preview": preview, "trial": trial}))
"""

TRANSPORT = (
    pilot.MCP_CLIENT
    + """
import httpx
from datetime import datetime, timedelta, timezone
with Client(c["base"], c["manager"]) as manager:
    status = manager.flow_tree(c["tree"])
    receipt = manager.verify_exchange_completion(c["ws"], c["cycle"])
    assert status["effects"] == 1
    assert {r["owner"]: (r["resource"], r["epoch"]) for r in receipt["held"]} == {
        c["manager_id"]: ("second", 2), c["user"]: ("first", 2),
    }
    legacy = c["old"]
    if legacy:
        with Client(c["base"], legacy["key"]) as old:
            migrated = old.flow_tree(legacy["tree"])
            prior = legacy["snapshot"]
            # Flow v2 adds per-node aggregates and sequence numbers to the old view.
            assert len(migrated["flows"]) == len(prior["flows"])
            for name, old_flow in prior["flows"].items():
                assert {k: migrated["flows"][name][k] for k in old_flow} == old_flow
            assert migrated["tree"] == prior["tree"] and migrated["effects"] == prior["effects"]
            assert migrated["seq"] >= prior["seq"]
            assert old.flow_operation(legacy["tree"], legacy["op"]) == (
                legacy["receipt"] | {"replayed": True}
            )
            assert old.flow_tree(legacy["tree"]) == migrated

attention = {"workspace": c["ws"], "recipient": c["manager_id"], "request_id": "pilot-attn",
             "text": "inspect the reservation change", "priority": 7, "cost": 1,
             "deadline": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}
agent = MCP(c["agent"])
try:
    item = agent.tool("ais_sync_request_attention", attention)
finally:
    agent.close()
manager = MCP(c["manager"])
try:
    drained = manager.tool("ais_sync_drain_attention", {"workspace": c["ws"]})
finally:
    manager.close()
assert drained["delivered"] == [item["id"]] and not drained["approval_granted"]

with httpx.Client(base_url=c["base"], headers={"X-API-Key": c["agent"]}) as rest:
    path = "/v1/sync/flows/" + c["tree"] + "/ops"
    commit = {"op": "commit", "flow": "child", "epoch": 1}
    bad = rest.post(path, json=commit | {"result_sha256": "r" * 64})
    assert bad.status_code == 422, bad.text
    assert bad.json()["detail"] == [
        {"field": ["body", "commit"], "code": "string_pattern_mismatch"}
    ], bad.text
    good = rest.post(path, json=commit | {"result_sha256": "c" * 64})
    assert good.status_code == 200, good.text

with Client(c["base"], c["manager"]) as manager:
    assert not manager.drain_attention(c["ws"])["delivered"]
    inbox = manager.sync_inbox(c["ws"])
    assert sum(msg["kind"] == "attention" for msg in inbox["messages"]) == 1
print(json.dumps({"valid_digest": good.status_code, "invalid_digest": bad.status_code,
                  "effects": status["effects"], "exchanged": len(receipt["held"]),
                  "attention_delivered": len(drained["delivered"]), "legacy_verified": bool(c["old"])}))
"""
)


def python(install, script, data):
    return json.loads(install.py(script, None, client=True, input=json.dumps(data), timeout=80))


def typescript(install, script, data):
    return json.loads(
        pilot.capture(
            ["node", "--input-type=module", "-e", script],
            cwd=install.client,
            env=install.env(None, client=True),
            input=json.dumps(data),
            timeout=80,
        )
    )


def prepare_upgrade(install, server, owner):
    _, key = install.issue(owner, "legacy-flow", {"m": ("manager", ["sync"])})["m"]
    return python(install, LEGACY_FLOW, {"base": server.base, "manager": key}) | {"key": key}


def validate(install, server, owner, label, old_state=None):
    keys = install.issue(
        owner, label + "-sync", {"m": ("manager", ["sync", "audit"]), "a": ("agent", ["sync"])}
    )
    config = {
        "base": server.base,
        "url": server.base,
        "manager_id": keys["m"][0],
        "manager": keys["m"][1],
        "user": keys["a"][0],
        "agent": keys["a"][1],
        "sdk": (install.client / "sdk/typescript/dist/index.js").as_uri(),
    }
    prepared = python(install, PREPARE, config | {"scenario": model(), "protocol": protocol()})
    config.update(prepared)
    output = typescript(install, NODE, config)
    result = python(install, TRANSPORT, config | output | {"old": old_state})
    pilot.check(f"{label}: TypeScript, REST, MCP and Python Sync and Audit roundtrip", True, result)
    if old_state:
        pilot.check(
            f"{label}: T78 Flow retained and its prior effect replayed", result["legacy_verified"]
        )
    return result


if __name__ == "__main__":
    import sys

    raise SystemExit(pilot.main(extension=sys.modules[__name__]))
