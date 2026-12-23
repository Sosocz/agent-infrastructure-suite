from fractions import Fraction
from itertools import product
from random import Random

import pytest
from pydantic import ValidationError

from backend.engines.psychometrics import AdaptiveTest, adaptive_test, probabilities


def brute_joint_worlds(spec):
    # Independent exhaustive enumeration of the complete item-response vector.
    names = tuple(spec.items)
    worlds = []
    for i, a in enumerate(spec.prior):
        for responses in product((False, True), repeat=len(names)):
            answers = dict(zip(names, responses, strict=True))
            if any(answers[k] != v for k, v in spec.observed.items()):
                continue
            mass = Fraction(a.weight)
            for name, response in answers.items():
                p = Fraction(spec.items[name].success_ppm[i], 1_000_000)
                mass *= p if response else 1 - p
            worlds.append((Fraction(a.ability_milli, 1000), answers, mass))

    def risk(rows):
        total = sum(m for _, _, m in rows)
        mean = sum(x * m for x, _, m in rows) / total
        return sum(m * (x - mean) ** 2 for x, _, m in rows) / total

    def enumerate_policies(rows, available, budget, horizon):
        best = risk(rows)
        if not horizon:
            return best
        total = sum(m for _, _, m in rows)
        for name in available:
            cost = spec.items[name].cost
            if cost > budget:
                continue
            rest = tuple(n for n in available if n != name)
            value = Fraction(0)
            for outcome in (False, True):
                branch = [r for r in rows if r[1][name] == outcome]
                probability = sum(m for _, _, m in branch) / total
                value += probability * enumerate_policies(branch, rest, budget - cost, horizon - 1)
            best = min(best, value)
        return best

    return enumerate_policies(
        worlds, tuple(n for n in names if n not in spec.observed), spec.budget, spec.horizon
    )


def test_factorized_planner_matches_exhaustive_joint_worlds():
    rng = Random(7839)
    for i in range(60):
        items = {
            f"q{j}": {
                "kind": "table",
                "success_ppm": [rng.randint(1, 999999) for _ in range(3)],
                "cost": rng.randint(1, 4),
            }
            for j in range(4)
        }
        spec = AdaptiveTest(
            unit="units",
            prior=[{"ability_milli": a, "weight": rng.randint(1, 5)} for a in (-1000, 0, 1000)],
            items=items,
            observed={"q0": bool(i % 2)} if i % 3 == 0 else {},
            budget=rng.randint(0, 8),
            horizon=rng.randint(0, 3),
        )
        result = adaptive_test(spec)
        assert result["status"] == "optimal"
        assert Fraction(result["expected_terminal_variance"]) == brute_joint_worlds(spec)
        assert Fraction(result["expected_terminal_variance"]) <= Fraction(
            result["greedy_terminal_variance"]
        )
        assert result["worst_cost"] <= spec.budget
        assert sum(Fraction(p["mass"]) for p in result["posterior"]) == 1


def test_rasch_grid_update_and_bounded_fallback():
    prior = [{"ability_milli": a, "weight": 1} for a in (-1000, 0, 1000)]
    items = {
        "a": {"kind": "2pl", "difficulty_milli": 0, "cost": 1},
        "b": {"kind": "2pl", "difficulty_milli": 1000, "cost": 1},
    }
    spec = AdaptiveTest(
        unit="units", prior=prior, items=items, observed={"a": True}, budget=1, horizon=1
    )
    assert probabilities(spec)["a"] == (268941, 500000, 731059)
    got = adaptive_test(spec)
    assert Fraction(got["posterior_mean"]) > 0 and got["policy"]["item"] == "b"
    bounded = adaptive_test(spec.model_copy(update={"max_states": 1}))
    assert bounded["status"] == "bounded" and bounded["policy"] == got["policy"]
    with pytest.raises(ValidationError):
        AdaptiveTest(
            unit="units",
            prior=prior,
            items={"a": {"kind": "table", "success_ppm": [1, 2], "cost": 1}},
            budget=1,
            horizon=1,
        )


def test_lookahead_can_choose_different_items_on_each_outcome():
    values = [
        ([55294, 60952, 837983], 1),
        ([183866, 390968, 599057], 1),
        ([113666, 854150, 921530], 4),
        ([186968, 648173, 753291], 4),
        ([161599, 239771, 976673], 3),
    ]
    spec = AdaptiveTest(
        unit="units",
        prior=[{"ability_milli": a, "weight": w} for a, w in [(-2000, 3), (0, 5), (2000, 1)]],
        items={
            f"q{i}": {"kind": "table", "success_ppm": p, "cost": c}
            for i, (p, c) in enumerate(values)
        },
        budget=5,
        horizon=2,
    )
    got = adaptive_test(spec)
    assert Fraction(got["expected_terminal_variance"]) < Fraction(
        got["greedy_terminal_variance"]
    ) * Fraction(9, 10)
    assert got["policy"]["failure"]["item"] != got["policy"]["success"]["item"]
    assert Fraction(got["expected_terminal_variance"]) == brute_joint_worlds(spec)
