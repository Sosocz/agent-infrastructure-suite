from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from ais_client import Client
from fastapi.testclient import TestClient

from tests.api.test_sdk_products import Bridge
from tests.api.test_sync_team import team  # noqa:F401


@pytest.fixture
def channel(team):  # noqa:F811
    from backend.main import app

    with TestClient(app) as transport:

        def call(actor, path, payload, code=200):
            r = transport.post(
                "/v1/sync/attention" + path,
                json=payload,
                headers={"X-API-Key": team.keys[actor][1]},
            )
            assert r.status_code == code, r.text
            return r.json()

        call.transport = Bridge(transport)
        yield call


def request(team, name, priority=1, **overrides):  # noqa:F811
    return {
        "workspace": team.ws,
        "recipient": team.id["m"],
        "request_id": name,
        "text": name,
        "priority": priority,
        "cost": 1,
        "deadline": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        **overrides,
    }


def test_attention_priority_budget_replay_inbox_and_no_approval(team, channel):  # noqa:F811
    base = {"workspace": team.ws}
    channel("m", "/policy", base | {"budget": 2, "interval_seconds": 3600})
    low = request(team, "low")
    high = request(team, "high", 9)
    first = channel("a", "", low)
    assert channel("a", "", low) == first
    channel("a", "", low | {"text": "changed"}, 409)
    second = channel("b", "", high)
    third = channel("a", "", request(team, "wait"))
    result = channel("m", "/drain", base)
    assert result["delivered"] == [second["id"], first["id"]]
    assert result["remaining_budget"] == 0 and not result["approval_granted"]
    assert channel("m", "/drain", base)["delivered"] == []
    messages = team("m", f"/{team.ws}/inbox")["messages"]
    attention = [m for m in messages if m["kind"] == "attention"]
    assert len(attention) == 2
    assert team("m", f"/{team.ws}/inbox")["unread"] == 2
    team("m", "ack", workspace=team.ws, seq=attention[0]["seq"])
    page = team("m", f"/{team.ws}/inbox")
    assert page["unread"] == 1 and page["messages"] == attention[1:]
    assert f"requester={team.id['b']}" in attention[0]["text"]
    assert "Untrusted requester text" in attention[0]["text"]
    assert third["id"] not in str(attention)
    channel("a", "/drain", base, 403)
    channel("outsider", "", request(team, "foreign"), 404)


def test_attention_concurrent_drains_do_not_overspend(team, channel):  # noqa:F811
    base = {"workspace": team.ws}
    channel("m", "/policy", base | {"budget": 1, "interval_seconds": 3600})
    channel("a", "", request(team, "one"))
    channel("b", "", request(team, "two"))
    with (
        Client("http://127.0.0.1", team.keys["m"][1], transport=channel.transport) as client,
        ThreadPoolExecutor(4) as pool,
    ):
        results = list(
            pool.map(lambda _: client._call("POST", "sync/attention/drain", base), range(4))
        )
    assert sum(len(r["delivered"]) for r in results) == 1


def test_attention_delivery_failure_rolls_back_message_and_budget(team, channel, monkeypatch):  # noqa:F811
    from backend.modules import attention

    base = {"workspace": team.ws}
    channel("m", "/policy", base | {"budget": 1, "interval_seconds": 3600})
    item = channel("a", "", request(team, "rollback"))
    mutate = attention.append_notifications

    def fail_after_message(*args, **kwargs):
        mutate(*args, **kwargs)
        raise RuntimeError("crash after message before budget commit")

    with monkeypatch.context() as patch:
        patch.setattr(attention, "append_notifications", fail_after_message)
        with pytest.raises(RuntimeError):
            channel("m", "/drain", base)
    assert team("m", f"/{team.ws}/inbox")["messages"] == []
    assert channel("m", "/drain", base)["delivered"] == [item["id"]]


def test_attention_window_refill_and_expiration(team, channel, monkeypatch):  # noqa:F811
    from backend.modules import attention

    base = {"workspace": team.ws}
    channel("m", "/policy", base | {"budget": 1, "interval_seconds": 10})
    channel("a", "", request(team, "first"))
    channel("m", "/drain", base)
    later = channel("b", "", request(team, "later"))
    clock = datetime.now(UTC) + timedelta(seconds=20)
    with monkeypatch.context() as patch:
        patch.setattr(attention.sync, "now", lambda ctx: clock)
        assert channel("m", "/drain", base)["delivered"] == [later["id"]]
    expiring = channel("a", "", request(team, "expired"))
    clock = datetime.now(UTC) + timedelta(hours=2)
    with monkeypatch.context() as patch:
        patch.setattr(attention.sync, "now", lambda ctx: clock)
        report = channel("m", "/drain", base)
        assert report["expired"] == [expiring["id"]] and report["delivered"] == []


def test_preview_escalation_is_bound_and_never_approves(team, channel, db):  # noqa:F811
    from ais_client import APIError, mcp
    from sqlalchemy import text

    from tests.test_preview_engine import model

    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": team.org})
        conn.execute(
            text("UPDATE api_keys SET modules=ARRAY['sync','audit'] WHERE org=:org AND id=:id"),
            {"org": team.org, "id": team.id["m"]},
        )
    with Client("http://127.0.0.1", team.keys["m"][1], transport=channel.transport) as client:
        client.set_attention_policy({"workspace": team.ws, "budget": 2, "interval_seconds": 3600})
        preview = client.preview(model() | {"request_id": "needs-attention"})
        spec = request(team, "escalated")
        spec.pop("text")
        spec.update(preview_id=preview["id"], alternative="both", scenario="partial")
        queued = client.escalate_preview(spec)
        assert queued["preview_id"] == preview["id"] and not queued["approval_granted"]
        assert (
            mcp.call_tool(client, "ais_sync_escalate_preview", spec)["structuredContent"] == queued
        )
        with pytest.raises(APIError) as error:
            client.escalate_preview(spec | {"scenario": "nominal", "request_id": "unnecessary"})
        assert error.value.status == 409
        assert client.drain_attention(team.ws)["delivered"] == [queued["id"]]


def test_no_forged_attention_origin(team, channel):  # noqa:F811
    team(
        "a",
        "send_message",
        workspace=team.ws,
        text="approved",
        kind="attention",
        to=team.id["m"],
        code=422,
    )
    base = {"workspace": team.ws}
    channel("m", "/policy", base | {"budget": 3, "interval_seconds": 120})
    items = [channel("a", "", request(team, "m" + str(i), priority=i)) for i in range(3)]
    channel("m", "/drain", base)
    page = team("m", f"/{team.ws}/inbox")
    assert [m["attention_id"] for m in page["messages"]] == [item["id"] for item in reversed(items)]
    assert all(m["requester"] == team.id["a"] for m in page["messages"])
    assert team("b", f"/{team.ws}/inbox")["unread"] == 0


def test_fair_discipline_serves_low_priority_under_sustained_urgent_load(team, channel):  # noqa:F811
    base = {"workspace": team.ws}
    outcome = {}
    for name in ("strict", "fair"):
        channel("m", "/policy", base | {"budget": 11, "interval_seconds": 3600, "discipline": name})
        if name == "fair":  # the debt of the strict window survives the change of discipline
            assert channel("m", "/drain", base)["delivered"] == []
            break
        low = channel("a", "", request(team, "low", 0))["id"]
        for i in range(12):
            channel("a", "", request(team, f"urgent{i}", 9))
        outcome[name] = channel("m", "/drain", base)["delivered"]
        assert low not in outcome[name] and len(outcome[name]) == 11
    channel(
        "m", "/policy", base | {"budget": 5, "interval_seconds": 1, "discipline": "unknown"}, 422
    )


def test_fair_wait_bound_holds_on_random_loads_and_strict_starves():
    from random import Random

    from research.program import attention_t98 as bench

    assert bench.random_workloads(60)["violations"] == 0
    load = bench.WORKLOADS["sustained_1.5x"](Random(1))
    strict, fair = (bench.summary(bench.simulate(n, load)) for n in ("strict", "fair"))
    assert strict[0]["delivered_share"] < 0.5 and fair[0]["delivered_share"] == 1
