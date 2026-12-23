"""Property IDs from research/mathematics/v1-priority-engines.md."""

from datetime import timedelta
from itertools import product
from random import Random

import pytest

from backend.engines.contract import verdict
from backend.engines.coverage import coverage
from backend.engines.economics import costs
from backend.engines.trust import assess


def sample(key):
    return {"item": key, "status": "success", "sha256": "a" * 64, "format": "json"}


def test_p1_p2_p3_p4_p5_weighted_evidence_and_permutation():
    rng = Random(98401)
    weights = {str(i): rng.randint(1, 99) for i in range(50)}
    observations = []
    confirmed = set()
    declared = set()
    failed = set()
    for _ in range(150):
        item = rng.choice(list(weights))
        role = rng.choice(["agent", "observer"])
        row = sample(item)
        row["status"] = rng.choice(["success", "failed", "skipped", "success"])
        if rng.randrange(5) == 0:
            row["sha256"] = None
        observations.append((role, [row]))
        if role == "agent" and row["status"] == "success":
            declared.add(item)
        if role == "observer" and row["status"] == "failed":
            failed.add(item)
        if role == "observer" and row["status"] == "success" and row["sha256"]:
            confirmed.add(item)
        r = coverage(weights, observations, critical=["0", "1"])
        assert set(r["missing"]) == weights.keys() - confirmed
        assert r["done_weight"] == sum(weights[i] for i in confirmed)
        assert 0 <= r["done_weight"] <= r["total_weight"]
        assert set(r["overclaimed_items"]) == declared - confirmed
        assert set(r["failed_items"]) == failed - confirmed
        assert r["contradictions"] == len(failed & confirmed)
    for _ in range(100):
        rng.shuffle(observations)
        assert coverage(weights, observations, critical=["0", "1"]) == r


def test_overclaim_is_a_set_difference_not_a_difference_in_counts():
    batches = [("agent", [sample("a"), sample("b")]), ("observer", [sample("b"), sample("c")])]
    r = coverage(dict.fromkeys("abc", 1), batches, critical=[])
    assert r["overclaimed"] == 1 and r["overclaimed_items"] == ["a"]
    assert "overclaimed" not in coverage(dict.fromkeys("abc", 1), batches)


def test_p6_p7_p8_missing_critical_overrides_9999_of_10000():
    weights = {str(i): 1 for i in range(10000)}
    batches = [("observer", [sample(str(i)) for i in range(9999)])]
    r = coverage(weights, batches, critical=["9999"])
    assert r["critical_missing"] == ["9999"]
    assert verdict(
        {"minimum_coverage": "0.99"},
        done=r["done_weight"],
        total=r["total_weight"],
        elapsed=timedelta(),
        bill=0,
        settled=False,
        reviewed=False,
        formats={"json"},
        critical_missing=r["critical_missing"],
    ) == ["critical_missing"]
    for bad in (["does-not-exist"], ["0", "0"]):
        with pytest.raises(ValueError):
            coverage(weights, batches, critical=bad)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"done": 999999}, "coverage"),
        ({"elapsed": timedelta(seconds=5, microseconds=1)}, "deadline"),
        ({"bill": 21}, "cost"),
        ({"settled": False}, "cost_unconfirmed"),
        ({"formats": {"json", "unknown"}}, "format"),
        ({"reviewed": False}, "review"),
    ],
)
def test_p9_p12_p13_violations_in_isolation(change, code):
    rules = {
        "minimum_coverage": "1",
        "maximum_cost_micros": 20,
        "deadline_seconds": 5,
        "output_format": "json",
        "human_review": True,
    }
    facts = {
        "done": 1000000,
        "total": 1000000,
        "bill": 20,
        "elapsed": timedelta(seconds=5),
        "settled": True,
        "formats": {"json"},
        "reviewed": True,
    }
    assert verdict(rules, **facts) == []
    assert verdict(rules, **(facts | change)) == [code]


def line(i):
    return {
        "charge_id": str(i),
        "category": "tool" if i % 2 else "model",
        "attempt": str(i // 2),
        "model": "m" + str(i % 3),
        "amount_micros": 10**12,
        "basis": "billed",
        "outcome": "failed" if i % 3 else "success",
    }


def test_p14_p15_p16_exact_random_permutation_reconciliation():
    rng = Random(2101)
    billed = [line(i) for i in range(80)]
    rows = billed + billed[::2] + [r | {"amount_micros": 1, "basis": "estimated"} for r in billed]
    r = costs(billed)
    for _ in range(100):
        rng.shuffle(rows)
        assert costs(rows) == r
        assert sum(r["by_category"].values()) == sum(r["by_model"].values()) == 80 * 10**12
        assert 0 <= r["failed_micros"] <= r["total_micros"]


def test_p17_p18_aggregate_above_js_integer_limit():
    from backend.engines.economics import unit_cost

    result = costs([line(i) for i in range(10000)] + [line(10000) | {"amount_micros": 1}])
    assert result["total_micros"] == 10000000000000001
    assert unit_cost(10000000000000001, 3) == {"num": "10000000000000001", "den": "3"}
    assert unit_cost(30, 4) == {"num": "15", "den": "2"}
    assert unit_cost(10, 0) is None
    with pytest.raises(ValueError):
        costs([line(0) | {"amount_micros": 10**12 + 1}])


def test_p19_one_critical_failure_blocks_even_with_indeterminate_checks():
    for states in product([True, False, None], repeat=6):
        result = assess(dict(zip("abcdef", states, strict=True)))
        if False in states:
            assert result["decision"] == "reject"
        elif None in states:
            assert result["decision"] == "unknown"
        else:
            assert result["decision"] == "accept"
