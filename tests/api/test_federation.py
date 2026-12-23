import pytest

from backend.engines.experiments import compare
from research.integration.decision import DIMENSIONS, assess_all, exhaustive, risk_check


def test_all_ternary_vectors():
    assert exhaustive() == {"reject": 6305, "unknown": 255, "accept": 1}
    subset = {name: True for name in DIMENSIONS[1:]}
    assert assess_all(subset)["decision"] == "unknown"
    assert assess_all(subset | {"coverage": False})["decision"] == "reject"
    with pytest.raises(ValueError):
        assess_all({"average": True})


def test_uncertainty_bounds():
    assert risk_check(1, None, upper_limit=0.05)["check"] is None
    assert risk_check(0, 0, upper_limit=0.05)["check"] is None
    assert risk_check(1, 99, upper_limit=0.05)["wilson_95"] == pytest.approx(
        [0.00176743, 0.0544862], abs=1e-6
    )
    assert risk_check(1, 99, upper_limit=0.05)["check"] is None
    assert risk_check(0, 100, upper_limit=0.05)["check"] is True
    assert risk_check(100, 0, upper_limit=0.05)["check"] is False
    for n in range(1, 101):
        previous = 0
        for failures in range(n + 1):
            low, high = risk_check(failures, n - failures, upper_limit=0.05)["wilson_95"]
            assert 0 <= previous <= low <= failures / n <= high <= 1
            previous = low


def test_mixed_metric_precision():
    assert compare([2**53 + 1], [float(2**53)])["mismatches"] == [0]
