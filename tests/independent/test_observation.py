"""Finite observation policies checked by independent exhaustive tree enumeration."""

from fractions import Fraction
from itertools import product
from random import Random

import pytest
from pydantic import ValidationError

from backend.engines.observation import ObservationPlan, plan_observations


def example():
    return {
        "unit": "synthetic_loss",
        "worlds": [
            {
                "name": str(i),
                "weight": 1,
                "losses": {"zero": 8 * (x ^ y), "one": 8 * (1 - (x ^ y))},
                "outcomes": {"header": str(x), "manifest": str(y)},
            }
            for i, (x, y) in enumerate(product((0, 1), repeat=2))
        ],
        "costs": {"header": 1, "manifest": 1},
        "budget": 2,
        "horizon": 2,
    }


def exhaustive(raw):
    rows = raw["worlds"]

    def trees(indices, available, remaining, budget):
        weight = sum(rows[i]["weight"] for i in indices)
        for action in rows[0]["losses"]:
            yield sum(rows[i]["weight"] * rows[i]["losses"][action] for i in indices), 0
        if not remaining:
            return
        for test in available:
            fee = raw["costs"][test]
            if fee > budget:
                continue
            outcomes = {rows[i]["outcomes"][test] for i in indices}
            branches = [
                list(
                    trees(
                        [i for i in indices if rows[i]["outcomes"][test] == outcome],
                        [t for t in available if t != test],
                        remaining - 1,
                        budget - fee,
                    )
                )
                for outcome in outcomes
            ]
            for children in product(*branches):
                yield sum(c[0] for c in children), fee * weight + sum(c[1] for c in children)

    best = min(
        loss + cost
        for loss, cost in trees(
            list(range(len(rows))), list(raw["costs"]), raw["horizon"], raw["budget"]
        )
    )
    return Fraction(best, sum(w["weight"] for w in rows))


def test_joint_observations_can_have_complementary_value():
    raw = example()
    report = plan_observations(ObservationPlan.model_validate(raw))
    assert report["status"] == "optimal" and report["net_information_value"] == "2"
    assert report["max_test_cost"] == 2 and not report["can_execute"]
    for horizon in (0, 1):
        report = plan_observations(ObservationPlan.model_validate(raw | {"horizon": horizon}))
        assert report["net_information_value"] == "0"
        assert report["tree"]["type"] == "decision"


def test_joint_optimizer_against_all_policy_trees():
    rng = Random(2319)
    for _ in range(60):
        raw = example()
        raw["budget"] = rng.randrange(5)
        raw["horizon"] = rng.randrange(3)
        raw["costs"] = {key: rng.randint(1, 3) for key in raw["costs"]}
        for world in raw["worlds"]:
            world["weight"] = rng.randint(1, 4)
            world["losses"] = {key: rng.randrange(12) for key in world["losses"]}
            world["outcomes"] = {key: str(rng.randrange(2)) for key in world["outcomes"]}
        report = plan_observations(ObservationPlan.model_validate(raw))
        expected = {
            action: Fraction(
                sum(w["weight"] * w["losses"][action] for w in raw["worlds"]),
                sum(w["weight"] for w in raw["worlds"]),
            )
            for action in raw["worlds"][0]["losses"]
        }
        assert report["expected_loss_by_decision"] == {k: str(v) for k, v in expected.items()}
        assert Fraction(report["risk_after"]) + Fraction(
            report["expected_test_cost"]
        ) == exhaustive(raw)
        assert report["max_test_cost"] <= raw["budget"]
        assert (
            0
            <= Fraction(report["net_information_value"])
            <= Fraction(report["perfect_information_value"])
        )


def test_resource_limit_produces_no_policy():
    report = plan_observations(ObservationPlan.model_validate(example() | {"max_states": 1}))
    assert report["status"] == "state_limit" and report["tree"] is None
    assert report["can_execute"] is False


def test_inconsistent_worlds_and_noninteger_costs_rejected():
    raw = example()
    raw["worlds"][0]["outcomes"].pop("header")
    with pytest.raises(ValidationError):
        ObservationPlan.model_validate(raw)
    raw = example()
    raw["costs"]["header"] = True
    with pytest.raises(ValidationError):
        ObservationPlan.model_validate(raw)
