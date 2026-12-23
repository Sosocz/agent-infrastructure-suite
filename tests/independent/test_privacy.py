"""Exactness of the sampler against the closed form, and the privacy loss it implies."""

from collections import Counter
from fractions import Fraction
from math import exp, log

import pytest

from backend.engines import privacy as engine


def order_shift(order, sensitivity):
    return int(order * sensitivity) + 1


def pmf(s2, reach=60):
    weights = {x: exp(-(x**2) / (2 * s2)) for x in range(-reach, reach + 1)}
    total = sum(weights.values())
    return {x: w / total for x, w in weights.items()}


@pytest.mark.parametrize("s2", [Fraction(1, 3), Fraction(5, 2), Fraction(20)])
def test_sampler_matches_the_closed_form(s2):
    n = 20_000
    counts = Counter(engine.discrete_gaussian(s2) for _ in range(n))
    expected = pmf(float(s2))
    cells = [(counts[x], n * p) for x, p in expected.items() if n * p >= 10]
    chi2 = sum((o - e) ** 2 / e for o, e in cells)
    # Six standard deviations above the mean of a chi-square: false alarms are negligible.
    assert chi2 < len(cells) + 6 * (2 * len(cells)) ** 0.5
    assert abs(sum(k * v for k, v in counts.items()) / n) < 6 * (float(s2) / n) ** 0.5


def test_bernoulli_exp_beyond_one():
    n = 20_000
    for x in (Fraction(0), Fraction(1, 2), Fraction(5, 2)):
        rate = sum(engine._bernoulli_exp(x) for _ in range(n)) / n
        assert abs(rate - exp(-x)) < 6 * (0.25 / n) ** 0.5


@pytest.mark.parametrize(("sensitivity", "rho"), [(1, 500_000), (4, 100_000), (1, 5_000_000)])
def test_renyi_divergence_stays_under_the_charged_loss(sensitivity, rho):
    """zCDP by definition: D_a(P||Q) <= rho a for every order a, computed on the exact law."""
    s2 = float(engine.noise_parameter(sensitivity**2, rho))
    reach = int(12 * s2**0.5) + 20
    norm = log(sum(exp(-(x**2) / (2 * s2)) for x in range(-reach, reach + 1)))

    def log_p(x):
        return -(x**2) / (2 * s2) - norm

    for order in (1.1, 2, 4, 8):
        # The integrand peaks at order * sensitivity: the range must reach well beyond it.
        terms = [
            exp(order * log_p(x) + (1 - order) * log_p(x - sensitivity))
            for x in range(-reach, reach + order_shift(order, sensitivity))
        ]
        assert log(sum(terms)) / (order - 1) <= rho / engine.MICRO * order + 1e-9


def test_announced_half_width_covers_95_percent():
    width = engine.half_width_95(1, 20_000)
    noise = [engine.release({"a": 0}, 1, 20_000)["a"] for _ in range(3000)]
    assert sum(abs(v) < width for v in noise) / len(noise) >= 0.95
