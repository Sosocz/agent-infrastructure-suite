from fractions import Fraction
from itertools import product

import pytest
from pydantic import ValidationError

from backend.engines.drift import Drift, assess


def spec(outcomes, **changes):
    return Drift.model_validate(
        {
            "target_ppm": 750000,
            "risk_ppm": 250000,
            "observations": [{"unit": str(i), "outcome": x} for i, x in enumerate(outcomes)],
        }
        | changes
    )


def test_anytime_false_alarm_bound_by_exhaustive_probability_tree():
    false_alarm = Fraction(0)
    expected_capital = Fraction(0)
    for path in product((False, True), repeat=8):
        mass = Fraction(1)
        previous = True
        for outcome in path:
            # Adapted null with success probability always at least 3/4.
            probability = Fraction(3, 4) if previous else Fraction(7, 8)
            mass *= probability if outcome else 1 - probability
            previous = outcome
        report = assess(spec(path))
        false_alarm += mass * report["alert"]
        expected_capital += mass * Fraction(report["e_value"])
    assert false_alarm <= Fraction(1, 4)
    assert expected_capital <= 1


def test_missing_outcomes_are_skipped_and_crossing_is_retained():
    report = assess(spec([False] * 8 + [True] * 50 + [None]))
    assert report["alert"] and report["first_crossing"] is not None
    assert Fraction(report["e_value"]) < 4 < Fraction(report["max_e_value"])
    assert report["missing"] == 1 and report["counted"] == 58
    assert report["can_execute"] is False
    assert assess(spec([None]))["e_value"] == "1"


def test_extreme_supported_parameters_stay_exact():
    for target in (1, 999999):
        report = assess(spec([False] * 512, target_ppm=target))
        assert Fraction(report["e_value"]) >= 1


def test_duplicate_units_and_integer_outcomes_rejected():
    raw = spec([True, False]).model_dump()
    raw["observations"][1]["unit"] = "0"
    with pytest.raises(ValidationError):
        Drift.model_validate(raw)
    with pytest.raises(ValidationError):
        spec([1])
