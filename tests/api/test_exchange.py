"""Database-backed consent, lease fencing and transaction boundaries."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from ais_client import APIError, Client, mcp
from fastapi.testclient import TestClient

from tests.api.test_sdk_products import URL, Bridge
from tests.api.test_sync_team import team  # noqa:F401


@pytest.fixture
def swap(team):  # noqa:F811
    from backend.main import app

    with TestClient(app) as transport:

        def client(who):
            return Client(URL, team.keys[who][1], transport=Bridge(transport))

        with client("a") as a, client("b") as b, client("c") as c, client("outsider") as outsider:
            actors = {"a": a, "b": b, "c": c}
            offers = {}
            for who, desired in zip("abc", "bca", strict=True):
                team(who, "reserve", workspace=team.ws, resources=[who], lease_seconds=600)
                spec = {"request_id": "o", "resource": who, "wants": [desired], "epoch": 1}
                actor = actors[who]
                receipt = actor.publish_resource_offer(team.ws, spec)
                assert actor.publish_resource_offer(team.ws, spec) == receipt
                offers[who] = receipt["id"]
            (plan,) = a.discover_exchange_cycle(team.ws)["cycles"]
            yield team, actors, outsider, plan, offers


def refused(status, fn, *args):
    with pytest.raises(APIError) as err:
        fn(*args)
    assert err.value.status == status


def leases(t):
    return {r["resource"]: r for r in t("m", f"/{t.ws}/reservations")["reservations"]}


def test_parallel_unanimous_settlement_and_fencing(swap):
    t, actors, outsider, plan, _ = swap
    ws, cycle = t.ws, plan["id"]
    before = leases(t)
    refused(404, outsider.accept_exchange, ws, cycle)
    refused(404, outsider.discover_exchange_cycle, ws)
    first = mcp.call_tool(
        actors["a"], "ais_sync_accept_exchange", {"workspace": ws, "cycle": cycle}
    )["structuredContent"]
    assert not first["settled"] and first["accepted"] == [t.id["a"]]
    assert actors["a"].accept_exchange(ws, cycle) == first
    refused(404, actors["b"].verify_exchange_completion, ws, cycle)
    assert leases(t) == before
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda who: actors[who].accept_exchange(ws, cycle), "bccb"))
    receipt = actors["a"].verify_exchange_completion(ws, cycle)
    assert receipt["settled"] and any(r == receipt for r in results)
    assert actors["b"].accept_exchange(ws, cycle) == receipt
    assert len(receipt["held"]) == 3
    refused(404, outsider.verify_exchange_completion, ws, cycle)
    after = leases(t)
    for name, new_owner in zip("abc", "cab", strict=True):
        assert after[name]["owner"] == t.id[new_owner]
        assert after[name]["epoch"] == 2
        assert after[name]["expires_at"] == before[name]["expires_at"]
        t(name, "release", workspace=ws, resources=[name], epochs={name: 1}, code=409)
        t(new_owner, "release", workspace=ws, resources=[name], epochs={name: 2})
    assert not leases(t)
    assert actors["c"].verify_exchange_completion(ws, cycle) == receipt


def test_withdraw_vote_replacement_cannot_reuse_old_consent(swap):
    t, actors, _, plan, offers = swap
    a, b, c = actors.values()
    ws, cycle = t.ws, plan["id"]
    a.accept_exchange(ws, cycle)
    b.accept_exchange(ws, cycle)
    refused(409, b.withdraw_resource_offer, ws, offers["a"])
    a.withdraw_resource_offer(ws, offers["a"])
    refused(409, c.accept_exchange, ws, cycle)
    spec = {"request_id": "o", "resource": "a", "epoch": 1, "wants": ["b"]}
    assert not a.publish_resource_offer(ws, spec)["active"]
    refused(409, a.publish_resource_offer, ws, spec | {"wants": ["c"]})
    a.publish_resource_offer(ws, spec | {"request_id": "another"})
    (new,) = c.discover_exchange_cycle(ws)["cycles"]
    assert new["id"] != cycle and not new["accepted"]
    assert not c.accept_exchange(ws, new["id"])["settled"]
    assert not a.accept_exchange(ws, new["id"])["settled"]
    assert b.accept_exchange(ws, new["id"])["settled"]


@pytest.mark.parametrize("event", ["renew", "revoke", "late_expiry", "rollback"])
def test_failed_settlement_never_moves_a_subset(swap, event, monkeypatch):
    from datetime import timedelta

    from backend.core import Context, revoke
    from backend.modules import exchange

    t, actors, _, plan, _ = swap
    ws, cycle = t.ws, plan["id"]
    a, b, c = actors.values()
    a.accept_exchange(ws, cycle)
    b.accept_exchange(ws, cycle)
    if event == "renew":
        t("b", "reserve", workspace=ws, resources=["b"], epochs={"b": 1})
    if event == "revoke":
        revoke(t.id["b"])
    before = leases(t)
    with monkeypatch.context() as patch:
        if event == "late_expiry":
            real = exchange.sync.now
            times = iter([0, 601])
            patch.setattr(
                exchange.sync, "now", lambda ctx: real(ctx) + timedelta(seconds=next(times))
            )
        if event == "rollback":
            create = Context.create

            def inject(ctx, kind, *args, **kwargs):
                if kind == exchange.RECEIPT:
                    raise exchange.HTTPException(409, "injected_failure")
                return create(ctx, kind, *args, **kwargs)

            patch.setattr(Context, "create", inject)
        refused(409, c.accept_exchange, ws, cycle)
    assert leases(t) == before
    refused(404, c.verify_exchange_completion, ws, cycle)
    if event in {"late_expiry", "rollback"}:
        assert c.accept_exchange(ws, cycle)["settled"]
