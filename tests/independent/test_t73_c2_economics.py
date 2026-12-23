"""T73-C2. Independent credit ledger recomputation and adversarial signed claims."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
from random import Random

import pytest
from fastapi import HTTPException

from tests.api.test_c3_economic_reservations import bank  # noqa: F401


def verify_ledger(transaction, expected):
    with transaction() as ctx:
        entries = [r["body"] for r in ctx.list("economic_entry").all()]
        entries.sort(key=lambda e: e["seq"])
        prev = "0" * 64
        balance = {"free": 100, "held": 0, "spent": 0, "uncovered": 0}
        reserved = {}
        for number, item in enumerate(entries, 1):
            assert item["seq"] == number and item["previous"] == prev
            body = {k: v for k, v in item.items() if k != "sha256"}
            prev = sha256(
                json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            ).hexdigest()
            assert item["sha256"] == prev
            operation, detail = item["operation"], item["details"]
            if item["kind"] == "reserved":
                amount = detail["quote"]["bound"]
                reserved[operation] = amount
                balance["free"] -= amount
                balance["held"] += amount
            elif item["kind"] == "cancelled":
                balance["free"] += reserved[operation]
                balance["held"] -= reserved[operation]
            elif item["kind"] == "settled":
                actual = detail["receipt"]["amount"]
                bound = reserved[operation]
                balance["held"] -= bound
                balance["spent"] += actual
                balance["free"] += max(0, bound - actual)
                balance["uncovered"] += max(0, actual - bound)
            else:
                assert item["kind"] == "unknown"
            assert balance == item["balances"]
            assert min(balance.values()) >= 0
            assert (
                balance["free"] + balance["held"] + balance["spent"] == 100 + balance["uncovered"]
            )
        assert balance == {k: expected[k] for k in balance}


def test_mixed_settlement_and_cancel_replay_matches_independent_ledger(bank):  # noqa: F811
    econ, call, transaction, quote, receipt, actor, _, _ = bank
    rng = Random(7302)
    for i in range(12):
        op = f"op{i}"
        bound = 3
        q, s = quote(op, bound)
        result = call(econ.reserve_credits, "budget", q, s, who=actor)
        assert call(econ.reserve_credits, "budget", q, s, who=actor) == result
        if i % 3 == 0:
            cancel = call(econ.cancel_reservation, "budget", op, who=actor)
            assert cancel["state"] == "cancelled"
            assert call(econ.cancel_reservation, "budget", op, who=actor) == cancel
        else:
            call(econ.mark_possible_effect, "budget", op, who=actor)
            assert call(econ.cancel_reservation, "budget", op, who=actor)["state"] == "unknown"
            final = receipt(op, rng.randint(0, bound))
            settled = call(econ.settle_reservation, "budget", *final)
            assert call(econ.settle_reservation, "budget", *final) == settled
    balance = call(econ.reservation_balance, "budget")
    assert balance["held"] == balance["uncovered"] == 0
    verify_ledger(transaction, balance)


def test_quote_identity_collision_and_signature_tampering_roll_back(bank):  # noqa: F811
    econ, call, transaction, quote, _, actor, _, _ = bank
    q, s = quote("one", 60, quote_id="stable")
    call(econ.reserve_credits, "budget", q, s, who=actor)
    before = call(econ.reservation_balance, "budget")
    with pytest.raises(HTTPException):
        call(econ.reserve_credits, "budget", *quote("two", 30, quote_id="stable"), who=actor)
    altered = deepcopy(q)
    altered["scope"] = "f" * 64
    with pytest.raises(HTTPException, match="invalid_economic_proof"):
        call(econ.reserve_credits, "budget", altered, s, who=actor)
    assert call(econ.reservation_balance, "budget") == before
    verify_ledger(transaction, before)


def test_competing_final_receipts_and_expired_unknown_hold(bank, monkeypatch):  # noqa: F811
    econ, call, transaction, quote, receipt, actor, _, _ = bank
    q, s = quote("one", 60)
    call(econ.reserve_credits, "budget", q, s, who=actor)
    call(econ.mark_possible_effect, "budget", "one", who=actor)
    monkeypatch.setattr(econ, "_credit_ms", lambda ctx: q["expires_ms"] + 1)
    assert call(econ.cancel_reservation, "budget", "one", who=actor)["state"] == "unknown"
    assert call(econ.reservation_balance, "budget")["held"] == 60

    def settle(amount):
        try:
            return call(econ.settle_reservation, "budget", *receipt("one", amount))["receipt"][
                "amount"
            ]
        except HTTPException as e:
            assert e.detail == "conflicting_economic_receipt"
            return None

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(settle, (30, 40)))
    assert outcomes.count(None) == 1
    winner = next(x for x in outcomes if x is not None)
    balance = call(econ.reservation_balance, "budget")
    assert balance["spent"] == winner and balance["free"] == 100 - winner and balance["held"] == 0
    verify_ledger(transaction, balance)


def test_usage_proof_is_not_transferable_between_operations(bank):  # noqa: F811
    econ, call, transaction, quote, receipt, actor, _, _ = bank
    for op in ("a", "b"):
        call(econ.reserve_credits, "budget", *quote(op), who=actor)
        call(econ.mark_possible_effect, "budget", op, who=actor)
    call(econ.settle_reservation, "budget", *receipt("a", 5, usage="one-use"))
    with pytest.raises(HTTPException):
        call(econ.settle_reservation, "budget", *receipt("b", 5, usage="one-use"))
    balance = call(econ.reservation_balance, "budget")
    assert balance["spent"] == 5 and balance["held"] == 10
    verify_ledger(transaction, balance)


def test_rebuild_detects_reservation_projection_divergence(bank):  # noqa: F811
    econ, call, transaction, quote, _, actor, _, _ = bank
    call(econ.reserve_credits, "budget", *quote("one"), who=actor)
    call(econ.mark_possible_effect, "budget", "one", who=actor)
    before = call(econ.rebuild_reservations, "budget")
    assert before["projection_matches"] is True
    with transaction() as ctx:
        row = ctx.get("economic_reservation", econ._credit_id("budget", "one"), lock=True)
        ctx.save(row, row["body"] | {"state": "reserved"})
    # A recovery check must not call a divergent mutable reservation projection current.
    result = call(econ.rebuild_reservations, "budget")
    assert result["operations"]["one"]["state"] == "unknown"
    assert result["projection_matches"] is False
    with pytest.raises(HTTPException, match="economic_projection_divergence"):
        call(econ.cancel_reservation, "budget", "one", who=actor)
    assert call(econ.reservation_balance, "budget")["held"] == 10


@pytest.mark.parametrize("kind", ["economic_quote", "economic_usage"])
def test_rebuild_refuses_missing_projection_indexes(bank, kind):  # noqa: F811
    econ, call, transaction, quote, receipt, actor, _, _ = bank
    call(econ.reserve_credits, "budget", *quote("one"), who=actor)
    call(econ.mark_possible_effect, "budget", "one", who=actor)
    call(econ.settle_reservation, "budget", *receipt("one", 5))
    result = call(econ.rebuild_reservations, "budget")
    assert result["projection_matches"] is True
    with transaction() as ctx:
        assert (
            ctx.sql("DELETE FROM resources WHERE org=:org AND kind=:kind", kind=kind).rowcount == 1
        )
    result = call(econ.rebuild_reservations, "budget")
    assert result["projection_matches"] is False
    assert result["balance"]["spent"] == 5
