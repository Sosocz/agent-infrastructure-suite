from datetime import timedelta
from fractions import Fraction
from itertools import permutations, product

import pytest

from backend.math_engine import costs, coverage, verdict


def work(item, digest="f" * 64):
    return {"item": item, "sha256": digest, "status": "success", "format": "json"}


@pytest.mark.parametrize("weights", [{}, {"x": 0}, {"x": False}, {"x": 1.5}, {"x": -1}])
def test_bad_weight_cannot_change_denominator(weights):
    with pytest.raises(ValueError):
        coverage(weights, [])


def test_unknown_evidence_is_never_counted():
    r = coverage({"x": 1}, [("observer", [work("x", "bogus")]), ("agent", [work("x")])])
    assert r["validated"] == 0 and r["claimed"] == 1


def test_exhaustive_small_manifests():
    weights = {"a": 1, "b": 2, "c": 5}
    for modes in product(range(4), repeat=3):
        agent = []
        observer = []
        for key, m in zip(weights, modes, strict=True):
            if m == 1:
                agent.append(work(key))
            elif m > 1:
                observer.extend([work(key)] * (m - 1))
        expected = sum(w for m, w in zip(modes, [1, 2, 5], strict=True) if m >= 2)
        groups = [("agent", agent), ("observer", observer)]
        r = coverage(weights, groups)
        assert r["done_weight"] == expected and r["weighted_ratio"] == expected / 8
        assert r["validated"] + len(r["missing"]) == 3
        assert r["duplicates"] == modes.count(3)
        assert coverage(weights, reversed(groups)) == r


def decide(done=1, total=1, minimum="1", **changes):
    facts = {
        "done": done,
        "total": total,
        "elapsed": timedelta(seconds=1),
        "bill": 0,
        "settled": True,
        "reviewed": True,
        "formats": {"json"},
    }
    rules = {
        "minimum_coverage": minimum,
        "output_format": "json",
        "human_review": True,
        "maximum_cost_micros": 0,
    }
    return verdict(rules, **(facts | changes))


@pytest.mark.parametrize(
    ("done", "total", "minimum"),
    [(2, 1, "1"), (-1, 1, "1"), (1, 0, "1"), (1, 1, "0"), (1, 1, "1.1")],
)
def test_invalid_bounds_fail_closed(done, total, minimum):
    with pytest.raises(ValueError):
        decide(done, total, minimum)


def test_exact_threshold_beyond_float_precision():
    assert decide(10**20 - 1, 10**20) == ["coverage"]
    for d in range(1, 51):
        for n in range(d + 1):
            fail = Fraction(n, d) < Fraction(19, 20)
            assert ("coverage" in decide(n, d, "0.95")) == fail


def test_missing_or_unrecognized_obligation_never_succeeds():
    with pytest.raises(ValueError):
        verdict(
            {"minimum_coverage": "1", "new_obligation": True},
            done=1,
            total=1,
            elapsed=timedelta(),
            bill=0,
            settled=True,
            reviewed=True,
            formats={"json"},
        )


def cost(k, v, b="billed"):
    return {
        "charge_id": k,
        "basis": b,
        "amount_micros": v,
        "attempt": "t",
        "outcome": "success",
        "category": "tool",
        "model": "m",
    }


def test_costs_order_invariant_and_conserved():
    rows = [cost("a", 8, "estimated"), cost("a", 7), cost("b", 4, "estimated"), cost("a", 7)]
    for p in permutations(rows):
        result = costs(p)
        assert (
            result["total_micros"]
            == 11
            == sum(result["by_model"].values())
            == sum(result["by_category"].values())
        )
        assert result["estimated_micros"] == 4 and not result["settled"]


@pytest.mark.parametrize(
    "delta",
    [
        {"amount_micros": -1},
        {"amount_micros": True},
        {"amount_micros": 1.2},
        {"basis": "invoiced"},
        {"currency": "USD"},
        {"outcome": "unknown"},
    ],
)
def test_invalid_money_or_state_not_silently_counted(delta):
    with pytest.raises(ValueError):
        costs([cost("a", 3) | delta])


def test_amount_conflicts_in_both_estimated_and_billed_rows():
    for basis in ("estimated", "billed"):
        with pytest.raises(ValueError, match="charge_conflict"):
            costs([cost("a", 1, basis), cost("a", 2, basis)])


def test_undecidable_critical_obligation_cannot_be_averaged_away():
    from backend.engines.trust import assess

    assert assess({"coverage": True, "contract": False, "costs": None}) == {
        "decision": "reject",
        "violations": ["contract"],
        "unknown": ["costs"],
    }
    assert assess({"a": True, "b": None})["decision"] == "unknown"
    assert assess({"a": True, "b": True})["decision"] == "accept"
    for checks in ({}, {"a": 1}, {"a": "yes"}):
        with pytest.raises(ValueError):
            assess(checks)
