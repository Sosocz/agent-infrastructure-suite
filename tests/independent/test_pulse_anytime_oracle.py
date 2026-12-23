"""Independent checks of the Pulse confidence sequence and finite-horizon detector."""

from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import product
from random import Random

from backend.engines import pulse_trial as e


def test_anytime_ppm_endpoints_against_high_precision_likelihoods():
    rng = Random(7839)
    cases = [(1, 10000), (9999, 10000), (10000, 10000), (0, 10000)]
    cases += [(rng.randrange(n + 1), n) for n in (10, 100, 1000, 10000) for _ in range(8)]
    with localcontext() as ctx:
        ctx.prec = 65
        grid = [Decimal.from_float(q) for q in e.ANYTIME_GRID]
        for s, n in cases:
            for alpha in (0.05, 1e-6 / 2048):
                lower, upper = e.anytime_interval(s, s, n, alpha)
                threshold = Decimal(2) / Decimal.from_float(alpha)
                for ppm, is_upper in ((lower, False), (upper, True)):
                    # The outward-rounded endpoint must be on the rejected side
                    # of the unrounded boundary (or at the physical endpoint).
                    if not 0 < ppm < e.PPM:
                        continue
                    p = Decimal(ppm) / e.PPM
                    total = sum(
                        (q / p) ** s * ((1 - q) / (1 - p)) ** (n - s)
                        for q in grid
                        if (q < p if is_upper else q > p)
                    ) / len(grid)
                    assert total >= threshold, (s, n, alpha, ppm, is_upper)


def test_confidence_sequence_ever_crossing_mass_exact():
    horizon = 32
    alpha = 0.1
    intervals = {
        (n, s): e.anytime_interval(s, s, n, alpha)
        for n in range(1, horizon + 1)
        for s in range(n + 1)
    }
    # Probability DP kills paths at their first exit, using exact rational mass.
    for p in (Fraction(1, 20), Fraction(1, 4), Fraction(1, 2), Fraction(19, 20)):
        alive = {0: Fraction(1)}
        exited = Fraction(0)
        for n in range(1, horizon + 1):
            next_alive = {}
            for s, mass in alive.items():
                for k, prob in ((s, 1 - p), (s + 1, p)):
                    lower, upper = intervals[n, k]
                    if lower <= p * e.PPM <= upper:
                        next_alive[k] = next_alive.get(k, 0) + mass * prob
                    else:
                        exited += mass * prob
            alive = next_alive
        assert sum(alive.values()) + exited == 1
        assert exited <= Fraction(1, 10)


def test_drift_any_false_alarm_under_adapted_conditional_floor():
    horizon = 8
    baseline = Fraction(3, 4)
    risk = Fraction(1, 10)
    alarm_mass = Fraction(0)
    for path in product((0, 1), repeat=horizon):
        mass = Fraction(1)
        for n, x in enumerate(path):
            # Conditional probability depends on the preceding result, but never
            # falls below the null floor. Independence is deliberately absent.
            p = baseline if not n or path[n - 1] else Fraction(7, 8)
            mass *= p if x else 1 - p
        outcomes = ["success" if x else "failure" for x in path]
        if e.drift_alarm(outcomes, float(baseline), float(risk), horizon) is not None:
            alarm_mass += mass
    assert 0 < alarm_mass <= risk


def test_unreliable_float_inversion_cannot_narrow_certified_bounds(monkeypatch):
    # Simulate a bad approximate inversion. Neither endpoint at the empirical
    # rate has evidence for rejection; the certificate must widen both sides.
    monkeypatch.setattr(e, "_grid_bound", lambda s, n, threshold, upper: s / n)
    assert e.anytime_interval(20, 20, 40, 0.05) == (0, e.PPM)
