"""Qualification entry point: precommitments, bounded evidence and conservative arithmetic."""

from copy import deepcopy
from fractions import Fraction
from itertools import product

import pytest

from backend.qualification import CONTEXT, GRID, digest, evaluate


def fixture(count=40):
    context = {key: digest(key) for key in CONTEXT}
    plan = {
        "id": "change",
        "context": context,
        "candidate_scope": "local-test",
        "mode": "qualification",
        "alpha_cap": 50_000,
        "min_pairs": 12,
        "schedule": [[f"pair-{i}", "AB" if i % 2 else "BA", "all"] for i in range(count)],
        "axes": [
            {
                "id": "quality",
                "target": 0,
                "high": 1,
                "orientation": 1,
                "alpha": 50_000,
                "scope": "all",
            }
        ],
        "critical": ["permission"],
    }
    pairs = [
        {
            "id": i,
            "order": order,
            "scope": scope,
            "trace": digest([i, order]),
            "values": {"quality": [0, 1]},
            "critical": {"permission": ["pass", "pass"]},
        }
        for i, order, scope in plan["schedule"]
    ]
    return plan, pairs


def assess(plan, pairs, **overrides):
    kwargs = {
        "expected_context": plan["context"],
        "expected_plan_sha256": digest(plan),
        "assumption": "bounded_conditional_mean",
    }
    return evaluate(plan, pairs, **(kwargs | overrides))


def test_qualified_insufficient_veto_missing_and_drift():
    plan, pairs = fixture()
    report = assess(plan, pairs)
    assert report["result"]["decision"] == "QUALIFIED"
    assert report["result"]["authorizes_action"] is False
    assert report["report_sha256"] == digest(
        {k: v for k, v in report.items() if k != "report_sha256"}
    )
    assert assess(plan, pairs[:5])["result"]["decision"] == "INSUFFICIENT"
    pairs[-1]["critical"]["permission"][1] = "fail"
    assert assess(plan, pairs)["result"]["decision"] == "BLOCK_CRITICAL"
    pairs[-1]["critical"]["permission"][1] = "unresolved"
    assert assess(plan, pairs)["result"]["decision"] == "HOLD_UNRESOLVED"
    pairs[-1]["critical"]["permission"][1] = "pass"
    pairs[-1]["values"]["quality"][1] = None
    assert assess(plan, pairs)["result"]["decision"] == "HOLD_UNRESOLVED"
    changed = plan["context"] | {"runtime": digest("new runtime")}
    with pytest.raises(ValueError):
        assess(plan, pairs, expected_context=changed)


def test_order_scope_and_precommitment_cannot_be_substituted():
    plan, pairs = fixture()
    with pytest.raises(ValueError):
        assess(plan, pairs, expected_plan_sha256="0" * 64)
    for key, value in [("id", "other"), ("order", "AB"), ("scope", "foreign")]:
        changed = deepcopy(pairs)
        changed[0][key] = value
        with pytest.raises(ValueError):
            assess(plan, changed)
    with pytest.raises(ValueError):
        assess(plan, pairs, assumption="unverified")


@pytest.mark.parametrize("bad", [True, "1", 2, 0])
def test_orientation_is_exact_and_signed(bad):
    plan, pairs = fixture()
    plan["axes"][0]["orientation"] = bad
    with pytest.raises(ValueError):
        assess(plan, pairs)


def test_grid_never_overstates_exact_wealth_on_all_short_paths():
    plan, pairs = fixture(8)
    plan["min_pairs"] = 1
    for outcomes in product((-1, 1), repeat=8):
        exact = [Fraction(1, 2), Fraction(1, 2)]
        for pair, delta in zip(pairs, outcomes):
            pair["values"]["quality"] = [int(delta < 0), int(delta > 0)]
            exact = [wealth * (1 + Fraction(delta, den)) for wealth, den in zip(exact, (4, 2))]
        state = assess(plan, pairs)["result"]["axes"]["quality"]
        assert all(Fraction(w, GRID) <= bound for w, bound in zip(state["w"], exact))


def test_risk_allocation_and_unresolved_scope_are_not_skipped():
    plan, pairs = fixture()
    plan["axes"][0]["alpha"] = 60_000
    with pytest.raises(ValueError):
        assess(plan, pairs)
    plan, pairs = fixture()
    pairs[0]["critical"].clear()
    with pytest.raises(ValueError):
        assess(plan, pairs)


def test_rehashed_forged_decision_is_recomputed():
    from backend.qualification import verify_report

    plan, pairs = fixture()
    report = assess(plan, pairs[:5])
    report["result"]["decision"] = "QUALIFIED"
    report["report_sha256"] = digest({k: v for k, v in report.items() if k != "report_sha256"})
    with pytest.raises(ValueError):
        verify_report(
            report,
            plan,
            pairs[:5],
            expected_context=plan["context"],
            expected_plan_sha256=digest(plan),
            assumption="bounded_conditional_mean",
        )
