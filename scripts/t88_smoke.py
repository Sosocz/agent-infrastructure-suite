"""T88 ZIP qualification of Pulse advice, adaptive planning and compact computation."""

from scripts import t75_pilot as pilot
from scripts import t79_smoke as base
from scripts import t85_smoke as previous
from tests.api.test_t86_sdk import FORECAST_SPEC, MCP, TS

versions = ("T78", "T88")
prepare_upgrade = base.prepare_upgrade


def validate(install, server, owner, label, old_state=None):
    regression = previous.validate(install, server, owner, label, old_state=old_state)
    _, key = install.issue(owner, label + "-pulse-advice", {"m": ("manager", ["audit", "sync"])})[
        "m"
    ]
    config = {
        "base": server.base,
        "key": key,
        "sdk": (install.client / "sdk/typescript/dist/index.js").as_uri(),
        "spec": FORECAST_SPEC,
    }
    received = base.typescript(install, TS, config)
    tool_receipts = base.python(
        install,
        MCP,
        config
        | {
            "id": received["forecast"]["id"],
            "adaptive": received["adaptive"]["id"],
            "collective": received["collective"]["id"],
            "compact": received["compact"]["id"],
        },
    )
    assert tool_receipts == {name: received[name] for name in tool_receipts}
    checks = {
        "tools": sorted(tool_receipts),
        "observation_linked": bool(received["observation"]["task"]),
        "compact_outputs": sorted(received["compact"]["result"]["outputs"]),
    }
    pilot.check(f"{label}: shipped Pulse advice and compact computation roundtrip", True, checks)
    roles = {
        "m": ("manager", ["audit", "coverage", "contracts", "economics"]),
        "o": ("observer", ["audit", "coverage", "economics"]),
    }
    keys = install.issue(owner, label + "-web-journey", roles)
    web_program = (pilot.ROOT / "scripts/master_journeys.py").read_text(encoding="utf-8")
    journey = base.python(
        install,
        web_program,
        {
            "api_url": server.base,
            "manager_key": keys["m"][1],
            "observer_id": keys["o"][0],
            "observer_key": keys["o"][1],
        },
    )
    pilot.check(f"{label}: WebMonitor through Contract with stale cache rejection", True, journey)
    return {"T85": regression, "T88": checks, "web_journey": journey}


if __name__ == "__main__":
    import sys

    raise SystemExit(pilot.main(extension=sys.modules[__name__]))
