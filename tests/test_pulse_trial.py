"""Prospective trial engine: exact bounds against an independent oracle, coverage, decisions."""

from fractions import Fraction
from math import comb
from random import Random

import pytest

from backend.engines.pulse_trial import PPM, clopper_pearson, evaluate, interval


def exact_tail(lo, hi, n, p):
    return sum(comb(n, k) * p**k * (1 - p) ** (n - k) for k in range(lo, hi + 1))


@pytest.mark.parametrize("s,n", [(0, 10), (10, 10), (3, 10), (7, 25), (50, 60), (1, 1)])
def test_bounds_solve_the_exact_tail_equations(s, n):
    alpha = 0.05
    lo, hi = clopper_pearson(s, n, alpha)
    # Rational oracle: just inside each bound the tail exceeds alpha/2, just outside it does not.
    side = Fraction(1, 40)
    if s > 0:
        assert exact_tail(s, n, n, Fraction(lo, PPM)) <= side
        assert exact_tail(s, n, n, Fraction(lo + 2, PPM)) > side
    else:
        assert lo == 0
    if s < n:
        assert exact_tail(0, s, n, Fraction(hi, PPM)) <= side
        assert exact_tail(0, s, n, Fraction(hi - 2, PPM)) > side
    else:
        assert hi == PPM


def test_textbook_value():
    # 0 successes in 10, 95 %: upper = 1 - 0.025^(1/10) = 0.3084971..., rounded up.
    assert clopper_pearson(0, 10, 0.05)[1] == 308498


def test_coverage_is_at_least_nominal():
    rng = Random(77)
    for p in (0.05, 0.3, 0.5, 0.9, 0.99):
        for n in (5, 20, 60):
            hits = 0
            for _ in range(400):
                s = sum(rng.random() < p for _ in range(n))
                lo, hi = clopper_pearson(s, n, 0.1)
                hits += lo <= p * PPM <= hi
            assert hits / 400 >= 0.85, (p, n, hits)  # nominal 0.90, simulation slack


def protocol(**extra):
    return {
        "baseline": "base",
        "candidates": ["cand"],
        "strata": {"easy": 1, "hard": 1},
        "target_ppm": 700_000,
        "retire_below_ppm": 300_000,
        "risk_ppm": 50_000,
        "units_per_stratum": 40,
    } | extra


def cohort(successes, failures, other=0, state="unknown"):
    return ["success"] * successes + ["failure"] * failures + [state] * other


def test_recommends_only_a_separated_candidate():
    arms = {
        "base": {"easy": cohort(20, 20), "hard": cohort(10, 30)},
        "cand": {"easy": cohort(40, 0), "hard": cohort(40, 0)},
    }
    r = evaluate(protocol(), arms)
    assert r["decision"] == "recommend" and r["recommended"] == "cand"
    assert r["can_execute"] is False and r["automatic_selection"] is False
    assert r["arms"]["cand"]["predicted_lower_ppm"] > r["arms"]["base"]["predicted_upper_ppm"]


def test_no_decision_before_the_fixed_sample():
    # Already separated after 10 units per cell, yet the frozen design asks for 40.
    arms = {
        "base": {"easy": cohort(0, 10), "hard": cohort(0, 10)},
        "cand": {"easy": cohort(10, 0), "hard": cohort(10, 0)},
    }
    r = evaluate(protocol(), arms)
    assert r["decision"] == "interim" and r["recommended"] is None and r["retire"] == []
    assert {"arm": "base", "stratum": "easy", "units": 10} in r["missing"]
    assert r["next_tests"][0]["units_needed"] == 30


def test_units_beyond_the_fixed_sample_never_count():
    late = cohort(40, 0) + cohort(0, 500)
    arms = {
        "base": {"easy": cohort(0, 40), "hard": cohort(0, 40)},
        "cand": {"easy": late, "hard": late},
    }
    assert evaluate(protocol(), arms)["recommended"] == "cand"


def test_task_mix_does_not_create_a_winner():
    # Same per-stratum rates (90 % easy, 30 % hard). Raw pooled rates would favour whoever
    # was tried on easy tasks; equal protocol weights give overlapping intervals.
    arms = {
        "base": {"easy": cohort(36, 4), "hard": cohort(12, 28)},
        "cand": {"easy": cohort(36, 4), "hard": cohort(12, 28)},
    }
    assert evaluate(protocol(), arms)["decision"] == "no_recommendation"


def test_retirement_criterion():
    arms = {
        "base": {"easy": cohort(30, 10), "hard": cohort(30, 10)},
        "cand": {"easy": cohort(0, 40), "hard": cohort(1, 39)},
    }
    r = evaluate(protocol(), arms)
    assert r["retire"] == ["cand"] and r["decision"] == "no_recommendation"


def test_unknown_units_take_either_value():
    arms = {
        "base": {"easy": cohort(0, 40), "hard": cohort(0, 40)},
        "cand": {"easy": cohort(0, 0, 40), "hard": cohort(0, 0, 40, "revoked")},
    }
    r = evaluate(protocol(), arms)
    assert r["arms"]["cand"]["predicted_lower_ppm"] == 0
    assert r["arms"]["cand"]["predicted_upper_ppm"] == PPM
    assert r["decision"] == "no_recommendation" and "cand" not in r["retire"]


def test_unknown_bounds_contain_every_completion():
    rng = Random(5)
    for _ in range(60):
        n = rng.randint(1, 30)
        sure = rng.randint(0, n)
        failed = rng.randint(0, n - sure)
        lo, hi = interval(sure, n - failed, n, 0.1)
        for s in range(sure, n - failed + 1):
            a, b = clopper_pearson(s, n, 0.1)
            assert lo <= a and b <= hi


def test_a_candidate_below_retirement_is_never_recommended():
    # Codex2 counterexample: target 30 %, retire 90 %: 50/100 beats 0/100 yet must retire.
    arms = {"base": {"easy": cohort(0, 100)}, "cand": {"easy": cohort(50, 50)}}
    p = protocol(
        strata={"easy": 1}, target_ppm=300_000, retire_below_ppm=900_000, units_per_stratum=100
    )
    r = evaluate(p, arms)
    assert r["recommended"] is None and r["retire"] == ["base", "cand"]
