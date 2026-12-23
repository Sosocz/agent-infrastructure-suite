"""Strict local synthetic credit reserve, real PostgreSQL and independent signed evidence."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException


@pytest.fixture
def bank(db):
    from backend.core import Context, issue
    from backend.modules import agent_economics as econ

    org = uuid4().hex
    manager = issue(org, "manager", ["economics"])[0]
    actor = issue(org, "agent", ["economics"])[0]
    provider = Ed25519PrivateKey.generate()
    pool = "budget"

    @contextmanager
    def transaction(who=manager):
        with db.begin() as conn:
            c = Context(conn, org, who, "manager" if who == manager else "agent", ["economics"])
            c.sql("SELECT set_config('suite.org',:org,true)")
            yield c

    def call(fn, *args, who=manager):
        with transaction(who) as c:
            return fn(c, *args)

    call(
        econ.open_reservations,
        pool,
        100,
        provider.public_key().public_bytes_raw().hex(),
        "provider",
    )

    def signed(op, bound=10, **changes):
        with transaction() as c:
            ms = c.sql(
                "SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint"
            ).scalar_one()
        body = {
            "org": org,
            "pool": pool,
            "operation": op,
            "actor": actor,
            "provider": "provider",
            "scope": "a" * 64,
            "unit": "DEMO-credit-v1",
            "bound": bound,
            "expires_ms": ms + 600000,
            "quote_id": op,
        }
        body.update(changes)
        sign = provider.sign(
            json.dumps(
                ["ais.economics.bound.v1", body], sort_keys=True, separators=(",", ":")
            ).encode()
        ).hex()
        return body, sign

    def final(op, amount, usage=None):
        body = {
            "org": org,
            "pool": pool,
            "operation": op,
            "provider": "provider",
            "scope": "a" * 64,
            "unit": "DEMO-credit-v1",
            "amount": amount,
            "usage_id": usage or op,
            "outcome": "charged",
            "final": True,
        }
        signature = provider.sign(
            json.dumps(
                ["ais.economics.receipt.v1", body], sort_keys=True, separators=(",", ":")
            ).encode()
        ).hex()
        return body, signature

    return econ, call, transaction, signed, final, actor, manager, org


def test_single_admission_and_no_unknown_release(bank):
    e, call, _, signed, final, actor, _, _ = bank
    quote, signature = signed("one", 70)
    args = ("budget", quote, signature)

    def reserve(_):
        return call(e.reserve_credits, *args, who=actor)

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(reserve, range(8)))
    assert all(r["operation"] == "one" for r in results)
    assert call(e.reservation_balance, "budget") == {
        "cap": 100,
        "free": 30,
        "held": 70,
        "spent": 0,
        "uncovered": 0,
        "frozen": False,
        "unit": "DEMO-credit-v1",
    }
    call(e.mark_possible_effect, "budget", "one", who=actor)
    assert call(e.cancel_reservation, "budget", "one", who=actor)["state"] == "unknown"
    with pytest.raises(HTTPException):
        call(e.mark_possible_effect, "budget", "one", who=actor)
    for _ in range(2):
        result = call(e.settle_reservation, "budget", *final("one", 40))
        assert result["state"] == "settled"
    assert call(e.reservation_balance, "budget")["free"] == 60
    with pytest.raises(HTTPException):
        call(e.settle_reservation, "budget", *final("one", 41))


def test_competing_bounds_rollback_and_cancellation(bank):
    e, call, transaction, signed, _, actor, _, _ = bank

    def reserve(name):
        try:
            return call(e.reserve_credits, "budget", *signed(name, 60), who=actor)["state"]
        except HTTPException as error:
            assert error.detail == "budget_exhausted"
            return "denied"

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(reserve, ("one", "two")))
    assert sorted(results) == ["denied", "reserved"]
    winner = ("one", "two")[results.index("reserved")]
    call(e.cancel_reservation, "budget", winner, who=actor)
    assert call(e.reservation_balance, "budget")["free"] == 100
    with pytest.raises(RuntimeError), transaction(actor) as c:
        e.reserve_credits(c, "budget", *signed("rollback"))
        raise RuntimeError("interruption")
    assert call(e.reservation_balance, "budget")["held"] == 0


def test_bound_breach_retains_bill_and_freezes(bank):
    e, call, _, signed, final, actor, _, _ = bank
    call(e.reserve_credits, "budget", *signed("one"), who=actor)
    call(e.mark_possible_effect, "budget", "one", who=actor)
    call(e.settle_reservation, "budget", *final("one", 150))
    balance = call(e.reservation_balance, "budget")
    assert balance == {
        "cap": 100,
        "free": 90,
        "held": 0,
        "spent": 150,
        "uncovered": 140,
        "frozen": True,
        "unit": "DEMO-credit-v1",
    }
    with pytest.raises(HTTPException):
        call(e.reserve_credits, "budget", *signed("two"), who=actor)


def test_current_permission_and_quote_binding(bank):
    e, call, _, signed, _, actor, _manager, _org = bank
    from backend.core import revoke

    for changes in ({"org": "other"}, {"scope": "changed"}, {"bound": True}, {"unit": "EUR"}):
        with pytest.raises(HTTPException):
            call(e.reserve_credits, "budget", *signed("bad", **changes), who=actor)
    q, s = signed("valid")
    call(e.reserve_credits, "budget", q, s, who=actor)
    with pytest.raises(HTTPException):
        call(e.reserve_credits, "budget", *signed("valid", 11), who=actor)
    revoke(actor)
    with pytest.raises(HTTPException):
        call(e.reserve_credits, "budget", q, s, who=actor)


def test_reconstruction_detects_projection_and_journal_damage(bank):
    e, call, transaction, signed, final, actor, _, _ = bank
    call(e.reserve_credits, "budget", *signed("one", 70), who=actor)
    call(e.mark_possible_effect, "budget", "one", who=actor)
    call(e.settle_reservation, "budget", *final("one", 40))
    rebuilt = call(e.rebuild_reservations, "budget")
    assert rebuilt["projection_matches"] and rebuilt["seq"] == 3
    assert rebuilt["balance"] == call(e.reservation_balance, "budget")
    with transaction() as c:
        row = e._credit_pool(c, "budget")
        c.save(row, row["body"] | {"free": 0})
    rebuilt = call(e.rebuild_reservations, "budget")
    assert not rebuilt["projection_matches"] and rebuilt["balance"]["free"] == 60
    with transaction() as c:
        # Importing an invalid new journal record is allowed as data, then
        # rejected by reconstruction. Existing entries are SQL-immutable.
        c.create(
            "economic_entry",
            {"pool": "budget", "seq": 4, "sha256": "0" * 64, "previous": "0" * 64},
            id="malformed",
        )
    with pytest.raises(HTTPException, match="economic_journal_inconsistent"):
        call(e.rebuild_reservations, "budget")


@pytest.mark.parametrize("value", [None, False, 0, ""])
@pytest.mark.parametrize("field", ["operation", "quote_id"])
def test_falsey_signed_identifiers_refused(bank, field, value):
    e, call, _, signed, _, actor, _, _ = bank
    with pytest.raises(HTTPException):
        call(e.reserve_credits, "budget", *signed("valid", **{field: value}), who=actor)


def test_unknown_projection_cannot_be_cancelled_after_partial_restore(bank):
    e, call, transaction, signed, _, actor, _, _ = bank
    call(e.reserve_credits, "budget", *signed("one", 70), who=actor)
    call(e.mark_possible_effect, "budget", "one", who=actor)
    with transaction() as c:
        row = c.get("economic_reservation", e._credit_id("budget", "one"), lock=True)
        c.save(row, row["body"] | {"state": "reserved"})
    assert not call(e.rebuild_reservations, "budget")["projection_matches"]
    with pytest.raises(HTTPException, match="economic_projection_divergence"):
        call(e.cancel_reservation, "budget", "one", who=actor)
    assert call(e.reservation_balance, "budget")["held"] == 70


def test_cancel_and_possible_effect_serialize_without_releasing_unknown(bank):
    from threading import Barrier

    e, call, _, signed, _, actor, _, _ = bank
    for i in range(12):
        op = "race" + str(i)
        call(e.reserve_credits, "budget", *signed(op, 1), who=actor)
        gate = Barrier(2, timeout=10)

        def run(fn, *, gate=gate, op=op):
            gate.wait()
            try:
                return call(fn, "budget", op, who=actor)["state"]
            except HTTPException as error:
                assert error.detail == "economic_reservation_unavailable"
                return "denied"

        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(run, [e.mark_possible_effect, e.cancel_reservation]))
        assert result in (["unknown", "unknown"], ["denied", "cancelled"])
        report = call(e.rebuild_reservations, "budget")
        assert report["projection_matches"]
        assert report["balance"]["held"] == sum(
            v["state"] == "unknown" for v in report["operations"].values()
        )


def _reserve_in_process(org, actor, pool, quote, signature, barrier):
    from backend.core import Context, engine
    from backend.modules.agent_economics import reserve_credits

    barrier.wait(timeout=20)
    with engine.begin() as conn:
        c = Context(conn, org, actor, "agent", ["economics"])
        c.sql("SELECT set_config('suite.org',:org,true)")
        return reserve_credits(c, pool, quote, signature)["state"]


def test_two_processes_same_operation(bank):
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context

    e, call, _, signed, _, actor, _, org = bank
    quote, signature = signed("same", 70)
    ctx = get_context("spawn")
    with ctx.Manager() as manager, ProcessPoolExecutor(2, mp_context=ctx) as pool:
        gate = manager.Barrier(2)
        futures = [
            pool.submit(_reserve_in_process, org, actor, "budget", quote, signature, gate)
            for _ in range(2)
        ]
        assert [f.result(timeout=30) for f in futures] == ["reserved", "reserved"]
    rebuilt = call(e.rebuild_reservations, "budget")
    assert (
        rebuilt["projection_matches"] and rebuilt["seq"] == 1 and rebuilt["balance"]["held"] == 70
    )
