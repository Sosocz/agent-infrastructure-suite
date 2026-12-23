from itertools import product

import pytest

from backend.engines.pulse import compare, summarize


def cohort(states, target=800000):
    return {
        "items": {str(i): i for i in range(len(states))},
        "target_ppm": target,
        "observer": "o",
        "protocol_sha256": "a" * 64,
        "ttl_seconds": 1,
        "capability": "math",
        "receipt": {"separation": "operator_issued", "registered_at_us": 0},
        "wait_seconds": 0,
        "events": [
            {"item": str(i), "outcome": s, "expires_at_us": 10}
            for i, s in enumerate(states)
            if s != "pending"
        ],
    }


def test_all_binary_completions():
    for n in range(1, 6):
        for states in product(["success", "failure", "unknown"], repeat=n):
            possible = [
                sum(bits)
                for bits in product([0, 1], repeat=n)
                if all(
                    s == "unknown" or (s == "success") == b
                    for s, b in zip(states, bits, strict=True)
                )
            ]
            for target in (1, 333333, 333334, 500000, 900000, 1000000):
                result = summarize(cohort(states, target), 0)
                assert [result["success_min"], result["success_max"]] == [
                    min(possible),
                    max(possible),
                ]
                passed = {x * 1000000 >= n * target for x in possible}
                assert result["cohort_target"] == (
                    "met"
                    if passed == {True}
                    else "missed"
                    if passed == {False}
                    else "indeterminate"
                )


def test_passive_example_and_expiry():
    data = cohort(["success"] * 11 + ["failure"] + ["pending"] * 8)
    data["items"]["13"] = None
    status = summarize(data, 9)
    assert (status["success_min"], status["success_max"]) == (11, 19)
    assert status["min_successes_to_meet"] == 5 and status["min_failures_to_miss"] == 4
    assert status["further_checks"] == ["12", "14", "15", "16", "17", "18", "19"]
    assert summarize(data, 10)["coverage_numerator"] == 0


def test_comparison():
    a, b = cohort(["failure", "indirect"]), cohort(["success", "success"])
    assert compare(a, b, 9)["cohort_change"] == "higher"
    assert compare(a, b, 10)["cohort_change"] == "indeterminate"
    a["receipt"]["separation"] = "same_member_explicit"
    with pytest.raises(ValueError):
        compare(a, b, 9)


def test_missing_receipt_never_counts_as_failure():
    data = cohort(["pending"])
    data["wait_seconds"] = 1
    before = summarize(data, 999999)
    after = summarize(data, 1000000)
    assert before["awaiting_receipts"] == ["0"] and not before["further_checks"]
    assert after["counts"] == {"overdue": 1} and after["further_checks"] == ["0"]
    assert before["cohort_target"] == after["cohort_target"] == "indeterminate"


def test_matched_comparison_requires_same_observation_rule():
    a, b = cohort(["failure"]), cohort(["success"])
    a["verify"] = {"criterion_sha256": "a" * 64, "revision": "v1"}
    with pytest.raises(ValueError, match="unmatched_cohorts"):
        compare(a, b, 0)
    b["verify"] = {"criterion_sha256": "b" * 64, "revision": "v2"}
    with pytest.raises(ValueError, match="unmatched_cohorts"):
        compare(a, b, 0)
    b["verify"]["criterion_sha256"] = a["verify"]["criterion_sha256"]
    assert compare(a, b, 0)["cohort_change"] == "higher"
