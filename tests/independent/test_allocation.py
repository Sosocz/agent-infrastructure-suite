from fractions import Fraction
from itertools import product
from random import Random

import pytest
from pydantic import ValidationError

from backend.engines.allocation import Allocation, allocate


def objective(cells, counts):
    total = sum(c["weight"] for c in cells.values())
    return sum(
        Fraction(c["weight"], total) ** 2
        * Fraction(c.get("variance_upper_ppm", 250_000), 1_000_000 * counts[k])
        for k, c in cells.items()
    )


def oracle(cells, budget):
    valid = []
    for options in product(
        *(range(max(1, c["current"]), c["maximum"] + 1) for c in cells.values())
    ):
        counts = dict(zip(cells, options, strict=True))
        cost = sum((counts[k] - c["current"]) * c["unit_cost"] for k, c in cells.items())
        if cost <= budget:
            valid.append(objective(cells, counts))
    return min(valid) if valid else None


def test_random_allocations_against_exhaustive_oracle():
    rng = Random(7839)
    for i in range(250):
        cells = {}
        for j in range(rng.randint(1, 5)):
            maximum = rng.randint(1, 5)
            cells[str(j)] = {
                "weight": rng.randint(1, 9),
                "unit_cost": 2 if i % 2 else rng.randint(1, 5),
                "maximum": maximum,
                "current": rng.randint(0, maximum),
                "variance_upper_ppm": rng.choice([0, 100000, 250000]),
            }
        budget = rng.randrange(25)
        spec = Allocation(unit="credits", strata=cells, budget=budget)
        got = allocate(spec)
        expected = oracle(cells, budget)
        if expected is None:
            assert got["status"] == "infeasible"
        else:
            assert got["status"] == "optimal"
            counts = {k: v["final"] for k, v in got["allocation"].items()}
            assert Fraction(got["variance_upper"]) == expected == objective(cells, counts)
            assert got["spent"] + got["remaining"] == budget
            assert got["remaining"] >= 0
            assert Fraction(got["optimality_gap"]) == 0
            bounded = allocate(spec.model_copy(update={"max_transitions": 1}))
            assert Fraction(bounded["optimal_variance_lower_bound"]) <= expected
            assert expected <= Fraction(bounded["variance_upper"])
            assert bounded["spent"] <= budget


def test_unequal_costs_greedy_can_fail_and_bound_remains_valid():
    cells = {
        "a": {"weight": 4, "current": 1, "maximum": 5, "unit_cost": 3},
        "b": {"weight": 12, "current": 5, "maximum": 10, "unit_cost": 2},
    }
    spec = Allocation(unit="observations", strata=cells, budget=4)
    got = allocate(spec)
    expected = oracle(cells, 4)
    assert got["method"] == "pareto_dynamic_program"
    assert Fraction(got["variance_upper"]) == expected
    bounded = allocate(spec.model_copy(update={"max_transitions": 1}))
    assert bounded["status"] == "bounded"
    assert (
        Fraction(bounded["optimal_variance_lower_bound"])
        <= expected
        < Fraction(bounded["variance_upper"])
    )
    assert bounded["spent"] <= 4


def test_missing_stratum_and_invalid_capacity():
    cell = {"weight": 1, "current": 0, "maximum": 1, "unit_cost": 9}
    got = allocate(Allocation(unit="units", strata={"a": cell}, budget=8))
    assert got["status"] == "infeasible" and got["mandatory_cost"] == 9
    with pytest.raises(ValidationError):
        Allocation(unit="units", strata={"a": cell | {"current": 2}}, budget=9)
