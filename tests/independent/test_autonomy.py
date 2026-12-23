"""Exact checks of the ladder's error bounds, independent of the engine's own arithmetic."""

import random
from fractions import Fraction
from math import exp, log

import pytest
from pydantic import ValidationError

from backend.engines import autonomy as engine


def ladder(*thetas, risk=50_000, run=1000, ttl=10**6):
    return engine.Ladder(
        levels=[
            {"name": f"l{i}", "max_failure_ppm": t, "max_loss": 10**i, "audit_ppm": 500_000}
            for i, t in enumerate(thetas, 1)
        ],
        risk_ppm=risk,
        alarm_run=run,
        evidence_ttl_seconds=ttl,
    )


def test_each_likelihood_ratio_is_a_supermartingale_on_the_whole_null():
    for theta in (Fraction(1, 1000), Fraction(1, 20), Fraction(1, 2)):
        for scale in engine.BELOW:
            q = theta * Fraction(scale)
            for i in range(21):
                p = theta + (1 - theta) * Fraction(i, 20)
                assert p * q / theta + (1 - p) * (1 - q) / (1 - theta) <= 1
        for q in map(Fraction, engine.alternatives(float(theta))):
            for i in range(21):
                p = theta * Fraction(i, 20)
                assert p * q / theta + (1 - p) * (1 - q) / (1 - theta) <= 1 + Fraction(1, 10**12)


def crossing_probability(theta, p, boundary, horizon):
    """Exact P(e-value ever reaches boundary within horizon), by dynamic programming on counts."""
    alive, crossed = {0: 1.0}, 0.0
    for n in range(1, horizon + 1):
        following = {}
        for f, mass in alive.items():
            for g, w in ((f, 1 - p), (f + 1, p)):
                if mass * w > 1e-15:
                    following[g] = following.get(g, 0.0) + mass * w
        alive = {}
        for f, mass in following.items():
            if engine.promotion_log_e(n, f, theta) >= boundary:
                crossed += mass
            else:
                alive[f] = mass
    return crossed


@pytest.mark.parametrize("theta", [0.05, 0.2])
def test_exact_false_promotion_probability_stays_below_the_epoch_risk(theta):
    alpha = 0.05
    at_boundary = crossing_probability(theta, theta, log(2 / alpha), 1200)
    worse = crossing_probability(theta, 1.5 * theta, log(2 / alpha), 1200)
    assert 0 < worse < at_boundary <= alpha / 2
    # The bound is not vacuous: a clearly better agent is promoted.
    assert crossing_probability(theta, theta / 10, log(2 / alpha), 1200) > 0.95


def test_lifetime_false_promotion_with_restarts():
    spec, runs = ladder(100_000, 20_000, risk=100_000, run=50), 400
    rng = random.Random(5)
    undeserved = 0
    for _ in range(runs):
        # Unsafe for level 2 (4 % > 2 %), deserves level 1. Alarms restart the evidence.
        state = engine.start(spec)
        for t in range(1200):
            engine.observe(spec, state, "failure" if rng.random() < 0.04 else "success", t)
            if state["level"] == 2:
                undeserved += 1
                break
    # Hoeffding slack for 400 runs at 1e-3: 0.093.
    assert undeserved / runs <= 0.1 + 0.093


def test_alarm_run_length_and_detection_delay():
    spec = ladder(50_000, run=200)
    rng = random.Random(8)

    def run_length(p, cap):
        state = engine.start(spec)
        state.update(level=1, last_us=0)
        for t in range(1, cap + 1):
            for change in engine.observe(
                spec, state, "failure" if rng.random() < p else "success", t
            ):
                if change["type"] == "failure_rate_alarm":
                    return t
        return cap

    # At the edge of the null the mean run is at least 200 (capping only lowers the estimate).
    assert sum(run_length(0.05, 2000) for _ in range(150)) / 150 >= 200
    assert sum(run_length(0.4, 2000) for _ in range(150)) / 150 < 25


def test_ladder_transitions_and_scope():
    spec = ladder(200_000, 50_000)
    state = engine.start(spec)
    assert engine.decide(spec, state, 1, True) == {"mode": "supervised", "required_level": 1}
    promised = engine.outlook(spec, state)["successes_needed_without_failure"]
    changes = []
    for t in range(promised):
        assert not changes
        changes = engine.observe(spec, state, "success", t)
    assert [c["to"] for c in changes] == [1]
    assert engine.decide(spec, state, 10, True)["mode"] == "autonomous"
    assert engine.decide(spec, state, 11, True) == {"mode": "supervised", "required_level": 2}
    assert engine.decide(spec, state, 1, False) == {"mode": "supervised", "required_level": None}
    assert engine.expire(spec, state, promised) is None
    assert engine.expire(spec, dict(state), 10**12 + promised)["to"] == 0
    assert engine.observe(spec, state, "critical", 99)[0]["type"] == "critical_incident"
    assert state["level"] == 0 and state["epoch"] == 2 and state["units"] == 0
    with pytest.raises(ValidationError):
        ladder(50_000, 200_000)
    assert exp(engine.promotion_log_e(0, 0, 0.1)) <= 1
