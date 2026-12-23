"""T85 pilot extension for discovery, plan binding, stratified allocation and SDK imports."""

from scripts import t75_pilot as pilot
from scripts import t79_smoke as base
from tests.api.test_t77_pulse_trial import protocol
from tests.api.test_t82_typescript import NODE_REGISTRY
from tests.independent.test_observation import example
from tests.test_preview_engine import model

versions = ("T78", "T85")
prepare_upgrade = base.prepare_upgrade

VALIDATE = (
    pilot.MCP_CLIENT
    + """
from datetime import datetime, timedelta, timezone
from ais_client.private_observation import PrivateObserver
from ais_client.web_monitor import WebMonitor
assert PrivateObserver.__name__ == 'PrivateObserver' and WebMonitor.__name__ == 'WebMonitor'
with Client(c["base"], c["manager"]) as m:
    plan = m.plan_observations(c["observation_plan"] | {"request_id": "pilot-observation"})
    request = {
        "workspace": c["ws"], "request_id": "root-sample", "plan_id": plan["id"],
        "measurement": plan["result"]["tree"]["name"], "unit": "bits", "max_age_seconds": 30,
        "deadline": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
    }
    receipt = m.request_observation(request)
    contract = m.observation_status(receipt["id"])["contract"]
    assert m.request_observation(request) == receipt
    assert contract["plan_input_sha256"] == plan["input_sha256"] and not receipt["can_execute"]
    mcp = MCP(c["manager"])
    try:
        cap = mcp.tool("ais_sync_resolve_capability", {"workspace": c["ws"], "capability": "inspect"})
        saved = mcp.tool("ais_audit_allocation_result", {"allocation_id": c["allocation"]})
    finally:
        mcp.close()
    assert cap["providers"][0]["provider"] == c["user"] and not cap["can_execute"]
    assert saved == m.allocation_result(c["allocation"]) and saved["result"]["status"] == "optimal"
print(json.dumps({"imports": 2, "advertisements": len(cap["providers"]),
                  "allocations": len(saved["result"]["allocation"]), "contract_linked": True}))
"""
)


def validate(install, server, owner, label, old_state=None):
    regression = base.validate(install, server, owner, label, old_state=old_state)
    keys = install.issue(
        owner, label + "-registry", {"m": ("manager", ["sync", "audit"]), "a": ("agent", ["sync"])}
    )
    config = {
        "base": server.base,
        "url": server.base,
        "manager": keys["m"][1],
        "user": keys["a"][0],
        "agent": keys["a"][1],
        "sdk": (install.client / "sdk/typescript/dist/index.js").as_uri(),
    }
    config.update(
        base.python(install, base.PREPARE, config | {"scenario": model(), "protocol": protocol()})
    )
    output = base.typescript(install, NODE_REGISTRY, config)
    result = base.python(install, VALIDATE, config | output | {"observation_plan": example()})
    pilot.check(
        f"{label}: shipped registry, Audit allocation, plan binding and SDK imports", True, result
    )
    return {"T79": regression, "T85": result}


if __name__ == "__main__":
    import sys

    raise SystemExit(pilot.main(extension=sys.modules[__name__]))
