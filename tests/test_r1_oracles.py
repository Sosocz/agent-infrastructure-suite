from fractions import Fraction
from itertools import combinations, product
from random import Random

import pytest

from backend.engines import coverage, economics, experiments, transfers


def test_two_digests_are_not_a_retry():
    row = {"item": "x", "status": "success", "format": "json", "sha256": "a" * 64}
    alt = row | {"sha256": "b" * 64}
    for batch in ([row, alt, row], [alt, row, row]):
        result = coverage.coverage({"x": 1}, [("observer", batch)], critical=[])
        assert result["validated"] == 0 and result["conflict_count"] == 1
        assert result["unknown_weight"] == 1 and result["duplicates"] == 1
        assert result["coverage_upper"] == {"num": "1", "den": "1"}
    assert coverage.coverage({"x": 1}, [("observer", [row, alt])], legacy=True)["validated"] == 1


def test_paid_is_not_complete():
    row = {
        "charge_id": "c",
        "amount_micros": 100,
        "basis": "billed",
        "outcome": "success",
        "category": "model",
        "model": "m",
        "attempt": "t",
    }
    result = economics.costs([row])
    assert result["known_charges_settled"] and not result["ledger_complete"]
    assert result["cost_lower_micros"] == 100 and result["cost_upper_micros"] is None


def test_tolerance_rational_for_all_numeric_pairs():
    a, b = 2**53, 2**53 + 2
    for x, y in product([a, float(a)], [b, float(b)]):
        assert not experiments.compare([x], [y], rel_tol=2.2204460492503126e-16)["within_tolerance"]


def check_bounds():
    count = 0
    for n in range(1, 7):
        weights = {str(i): i + 1 for i in range(n)}
        for states in product(range(3), repeat=n):
            p = {i for i in weights if states[int(i)] == 0}
            f = {i for i in weights if states[int(i)] == 1}
            q = sorted(weights.keys() - p - f)
            worlds = [
                Fraction(sum(weights[i] for i in p | set(chosen)), sum(weights.values()))
                for k in range(len(q) + 1)
                for chosen in combinations(q, k)
            ]
            bounds = coverage.bounds(weights, p, f)
            for threshold in ("0.25", "0.5", "0.75", "1"):
                expected = (
                    "pass"
                    if min(worlds) >= Fraction(threshold)
                    else "fail"
                    if max(worlds) < Fraction(threshold)
                    else "unknown"
                )
                assert coverage.threshold(bounds, threshold) == expected
                count += 1
    return count


def check_plans():
    rng = Random(1703)
    for _ in range(500):
        n = rng.randrange(1, 10)
        weights = {str(i): rng.randrange(1, 10) for i in range(n)}
        costs = {str(i): rng.randrange(20) for i in range(n)}
        deficit = rng.randrange(sum(weights.values()) + 3)
        best = min(
            (
                sum(costs[i] for i in s)
                for k in range(n + 1)
                for s in combinations(weights, k)
                if sum(weights[i] for i in s) >= deficit
            ),
            default=None,
        )
        result = economics.minimum_inspection(weights, costs, deficit)
        if best is None:
            assert result is None
        else:
            assert result["cost_micros"] == best
            ids = result["items"]
            assert len(ids) == len(set(ids)) and sum(weights[i] for i in ids) >= deficit
            assert sum(costs[i] for i in ids) == best
    return 500


def check_graphs():
    rng = Random(2911)
    for _ in range(1000):
        graph = {
            str(i): [str(j) for j in range(i) if rng.random() < 0.1]
            for i in range(rng.randrange(1, 50))
        }
        changed = {i for i in graph if rng.random() < 0.1}
        affected = set(changed)
        while True:
            update = affected | {
                i for i, parents in graph.items() if affected.intersection(parents)
            }
            if update == affected:
                break
            affected = update
        assert transfers.descendants(graph, changed) == affected
    return 1000


def test_oracles():
    assert (check_bounds(), check_plans(), check_graphs()) == (4368, 500, 1000)


def test_constraints():
    with pytest.raises(ValueError):
        coverage.bounds({"x": 1}, {"x"}, {"x"})
    with pytest.raises(ValueError):
        transfers.descendants({"a": ["b"], "b": ["a"]}, {"a"})
    with pytest.raises(ValueError):
        economics.minimum_inspection({"a": 1}, {"a": True}, 1)


def test_inspection_guard_and_scaling():
    weights = {"a": 999999, "b": 1000000}
    prices = {"a": 1, "b": 2}
    with pytest.raises(ValueError, match="inspection_limit"):
        economics.minimum_inspection(weights, prices, 1000001)
    result = economics.minimum_inspection({"a": 1000000, "b": 1000000}, prices, 1000001)
    assert result["cost_micros"] == 3
    assert economics.minimum_inspection(weights, prices, 0, mandatory=["b"])["items"] == ["b"]
