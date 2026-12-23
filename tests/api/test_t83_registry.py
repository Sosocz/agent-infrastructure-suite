import pytest
from ais_client import APIError, Client, mcp
from fastapi.testclient import TestClient

from tests.api.test_sdk_products import Bridge
from tests.api.test_sync_team import team  # noqa:F401


def clients(fixture):
    from backend.main import app

    transport = TestClient(app)
    return {
        label: Client("http://127.0.0.1", key, transport=Bridge(transport))
        for label, (_, key) in fixture.keys.items()
    }


def offer(resource, epoch=1, **fields):
    return {
        "resource": resource,
        "epoch": epoch,
        "capability": "summarize",
        "version": "2.1",
        "protocol": "rest",
        "unit_cost_micros": 200,
        "max_units": 10,
    } | fields


def test_catalogue_checks_scope_costs_and_epoch(team):  # noqa:F811
    sdk = clients(team)
    ws = team.ws
    team("a", "reserve", workspace=ws, resources=["worker/a"])
    team("b", "reserve", workspace=ws, resources=["worker/b"])
    a, b = sdk["a"], sdk["b"]
    spec = offer("worker/a")
    created = a.register_capability(ws, spec)
    assert a.register_capability(ws, spec) == created and not created["can_execute"]
    cases = [
        (a, spec | {"max_units": 15}, 409),
        (b, spec, 409),
        (a, spec | {"resource": "unknown"}, 404),
        (sdk["outsider"], spec, 404),
    ]
    for caller, advertisement, code in cases:
        with pytest.raises(APIError) as error:
            caller.register_capability(ws, advertisement)
        assert error.value.status == code
    b.register_capability(ws, offer("worker/b", unit_cost_micros=100, max_units=3, protocol="mcp"))

    def discover(**filters):
        resolved = sdk["c"].resolve_capability(ws, "summarize", **filters)
        assert not resolved["can_execute"] and resolved["cache_ttl_seconds"] == 0
        return [r["resource"] for r in resolved["providers"]]

    assert discover() == ["worker/b", "worker/a"]
    assert discover(min_units=5) == ["worker/a"]
    assert discover(protocol="mcp", max_unit_cost_micros=100) == ["worker/b"]
    assert discover(version="3.0") == []
    result = mcp.call_tool(
        sdk["m"], "ais_sync_resolve_capability", {"workspace": ws, "capability": "summarize"}
    )
    assert [r["resource"] for r in result["structuredContent"]["providers"]] == discover()
    with pytest.raises(APIError) as error:
        sdk["outsider"].resolve_capability(ws, "summarize")
    assert error.value.status == 404
    team("a", "reserve", workspace=ws, resources=["worker/a"], epochs={"worker/a": 1})
    assert discover() == ["worker/b"]
    a.register_capability(ws, offer("worker/a", epoch=2))
    assert discover() == ["worker/b", "worker/a"]


def test_exchange_invalidates_old_capability_and_updates_flow_projection(team):  # noqa:F811
    from backend.core import revoke

    sdk = clients(team)
    a, b, m = (sdk[x] for x in ("a", "b", "m"))
    ws = team.ws
    res = ["worker/a", "worker/b"]
    for actor, client, item, wanted in (("a", a, res[0], res[1]), ("b", b, res[1], res[0])):
        team(actor, "reserve", workspace=ws, resources=[item])
        client.register_capability(ws, offer(item))
        client.publish_resource_offer(
            ws, {"request_id": "bid", "resource": item, "epoch": 1, "wants": [wanted]}
        )
    before = m.reservation_flow(ws, res)["flows"]
    assert [row["epoch"] for row in before] == [1, 1]
    ident = a.discover_exchange_cycle(ws)["cycles"][0]["id"]
    assert not a.accept_exchange(ws, ident)["settled"]
    assert b.accept_exchange(ws, ident)["settled"]
    assert m.resolve_capability(ws, "summarize")["providers"] == []
    after = m.reservation_flow(ws, res)["flows"]
    for i, flow in enumerate(after):
        assert flow == before[i] | {"holder": before[1 - i]["holder"], "epoch": 2}
    b.register_capability(ws, offer(res[0], epoch=2))
    assert len(m.resolve_capability(ws, "summarize")["providers"]) == 1
    revoke(team.id["b"])
    assert m.resolve_capability(ws, "summarize")["providers"] == []
    assert m.reservation_flow(ws, res)["flows"] == after[1:]
