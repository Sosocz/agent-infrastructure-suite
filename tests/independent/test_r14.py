"""Check R14 by ordered path enumeration, with no binomial coefficient in the oracle."""

from fractions import Fraction
from itertools import product

import pytest

from research.benchmarks.r14 import crossing, interval


def all_paths(rate, horizon):
    hit = Fraction()
    for path in product((0, 1), repeat=horizon):
        null = mixture = Fraction(1)
        counts = [1, 1]
        excluded = False
        for bit in path:
            null *= rate if bit else 1 - rate
            mixture *= Fraction(counts[bit], sum(counts))
            counts[bit] += 1
            if mixture >= 20 * null:
                excluded = True
        if excluded:
            hit += null
    return hit


@pytest.mark.parametrize("p", [Fraction(j, 20) for j in (0, 1, 5, 10, 19, 20)])
def test_first_exit_exact(p):
    assert crossing(p, 9) == all_paths(p, 9)
    assert crossing(p, 128) <= Fraction(1, 20)


def test_log_roots_against_ordered_counts():
    for n in range(1, 14):
        for k in range(n + 1):
            lo, hi = interval(k, n)
            assert 0 <= lo <= k / n <= hi <= 1
            if k == 0:
                assert lo == 0
            if k == n:
                assert hi == 1
            for j in range(1, 40):
                p = Fraction(j, 40)
                null = p**k * (1 - p) ** (n - k)
                mixed = Fraction(1)
                counts = [1, 1]
                for bit in [1] * k + [0] * (n - k):
                    mixed *= Fraction(counts[bit], sum(counts))
                    counts[bit] += 1
                if mixed != 20 * null:
                    assert (lo < p < hi) == (mixed < 20 * null)
