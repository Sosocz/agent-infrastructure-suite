from itertools import product
from math import fsum
from random import Random

import pytest

from backend.engines import pulse_trial as e


def test_drift_matches_direct_sum_over_change_times():
    for seed in range(10):
        outcomes = Random(seed).choices(["failure", "success", "unknown"], weights=[6, 1, 1], k=12)
        baseline = 0.95
        horizon = len(outcomes)
        alpha = 0.05
        expected = None
        for t in range(1, horizon + 1):
            values = []
            for start in range(t):
                f = outcomes[start:t].count("failure")
                s = t - start - f
                values.extend(
                    (q / baseline) ** s * ((1 - q) / (1 - baseline)) ** f
                    for q in e.ANYTIME_GRID
                    if q < baseline
                )
            if fsum(values) / e.ANYTIME_POINTS >= horizon / alpha:
                expected = t
                break
        assert e.drift_alarm(outcomes, baseline, alpha, horizon) == expected


def test_anytime_exact_small_tree_crossing_and_unknown_bounds():
    alpha = 0.1
    intervals = {(s, n): e.anytime_interval(s, s, n, alpha) for n in range(9) for s in range(n + 1)}
    for p in [0.1, 0.5, 0.9]:
        mass = 0
        for xs in product([0, 1], repeat=8):
            for n in range(1, 9):
                lo, hi = intervals[sum(xs[:n]), n]
                if not lo <= p * e.PPM <= hi:
                    mass += p ** sum(xs) * (1 - p) ** (8 - sum(xs))
                    break
        assert mass <= alpha
    assert e.anytime_interval(2, 7, 8, alpha) == (intervals[2, 8][0], intervals[7, 8][1])
    with pytest.raises(ValueError):
        e.anytime_interval(1, 0, 1, alpha)


def test_full_protocol_risk_split_near_machine_precision():
    risk = 1e-6 / (2 * 16 * 64)
    assert e.anytime_interval(9999, 9999, 10000, risk)[1] == e.PPM
    assert e.anytime_interval(1, 1, 10000, risk)[0] == 0


def test_all_success_interval_at_maximum_sample_size():
    risk = 1e-6 / (2 * 16 * 64)
    lo, hi = e.anytime_interval(10**6, 10**6, 10**6, risk)
    assert 990_000 < lo < hi == e.PPM
