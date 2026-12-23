"""T73-C2 independent rational checks of provisional planning and e-process claims."""

import importlib.util
from copy import deepcopy
from fractions import Fraction
from itertools import product
from math import floor
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[2] / "research/validation/t73-c2/v6_check.py"
SPEC = importlib.util.spec_from_file_location("t73_v6_review", PATH)
REVIEW = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REVIEW)


@pytest.fixture(scope="module")
def prototype():
    if not REVIEW.ARCHIVE.exists():
        pytest.skip("the received V6 archive is only on the reference machine")
    return REVIEW.load_reference()[0]


@pytest.mark.parametrize(
    "strata,cap",
    [
        ([(Fraction(1), None, Fraction(1, 10), 1)], Fraction(1, 5)),
        (
            [
                (Fraction(0), Fraction(1), Fraction(0), 0),
                (Fraction(1), Fraction(1, 2), Fraction(1, 10), 0),
            ],
            Fraction(1, 5),
        ),
        (
            [(Fraction(1, 2), Fraction(0), Fraction(1), 0), (Fraction(1, 2), None, Fraction(0), 0)],
            Fraction(0),
        ),
        ([(Fraction(1, 3), Fraction(1), Fraction(1, 4), 4)] * 3, Fraction(1, 2)),
        ([(Fraction(1), Fraction(1), Fraction(1, 5), 1)], Fraction(1, 10)),
    ],
)
def test_selection_edge_cases_exact_solver(prototype, strata, cap):
    assert prototype.plan(strata, cap) == REVIEW.cp_reference(strata, cap)


def test_planning_success_is_not_realized_evidence(prototype):
    masses = [Fraction(9, 10), Fraction(1, 10)]
    rows = [(masses[0], Fraction(1, 20), Fraction(1, 20), 9), (masses[1], None, Fraction(1, 10), 4)]
    assert prototype.plan(rows, Fraction(1, 10)) == (4, Fraction(11, 200), (0, 1))
    assert not prototype.certify(masses, [Fraction(1, 20), None], Fraction(1, 10))
    assert not prototype.certify(masses, [Fraction(1, 20), Fraction(3, 4)], Fraction(1, 10))
    assert prototype.certify(masses, [Fraction(1, 20), Fraction(1, 10)], Fraction(1, 10))


def test_individual_coverage_cannot_replace_simultaneous_coverage(prototype):
    result = REVIEW.simultaneous_counterexample(prototype)
    assert result["pointwise_failure"] == "1/20"
    assert result["false_acceptance"] == "1/10"


def test_uncertain_mass_requires_worst_case_not_average(prototype):
    cap = Fraction(1, 2)
    scores = [Fraction(0), Fraction(1)]
    assert prototype.certify([Fraction(9, 10), Fraction(1, 10)], scores, cap)
    assert not prototype.certify([Fraction(1, 10), Fraction(9, 10)], scores, cap)
    # Both weight vectors fit a broad uncertain target. One success is insufficient.
    assert (
        max(
            sum(w * u for w, u in zip(mass, scores, strict=True))
            for mass in ([Fraction(9, 10), Fraction(1, 10)], [Fraction(1, 10), Fraction(9, 10)])
        )
        > cap
    )


def test_precommitted_bounded_mixture_exact_optional_stopping():
    # The null is E[d_t | history] <= 0. Fair independent signs realize its boundary.
    # This enumerates observation paths, without importing a qualification engine.
    alpha = Fraction(1, 5)
    horizon = 10
    crossing = 0
    for word in product((-1, 1), repeat=horizon):
        wealth = [Fraction(1, 2), Fraction(1, 2)]
        floor = [2**63, 2**63]
        ever = False
        for sign in word:
            for j, denominator in enumerate((4, 2)):
                wealth[j] *= Fraction(denominator + sign, denominator)
                floor[j] = floor[j] * (denominator + sign) // denominator
                assert Fraction(floor[j], 2**64) <= wealth[j]
            ever |= sum(floor) * alpha.numerator >= 2**64 * alpha.denominator
        crossing += ever
    assert Fraction(crossing, 2**horizon) <= alpha


def fixture_plan(count=32):
    from backend.qualification import CONTEXT, digest

    plan = {
        "id": "c2-fixed",
        "context": {k: digest(["c2", k]) for k in CONTEXT},
        "candidate_scope": "review",
        "mode": "qualification",
        "alpha_cap": 200000,
        "min_pairs": 1,
        "schedule": [[f"id{i}", "AB" if i % 2 else "BA", "frame"] for i in range(count)],
        "axes": [
            {
                "id": "score",
                "scope": "all",
                "target": 0,
                "high": 1,
                "orientation": 1,
                "alpha": 200000,
            }
        ],
        "critical": ["permission"],
    }
    pairs = [
        {
            "id": i,
            "order": order,
            "scope": scope,
            "trace": digest([i, "trace"]),
            "values": {"score": [0, 1]},
            "critical": {"permission": ["pass", "pass"]},
        }
        for i, order, scope in plan["schedule"]
    ]
    return plan, pairs


def evaluate(plan, pairs, context=None, committed=None):
    from backend import qualification

    return qualification.evaluate(
        plan,
        pairs,
        expected_context=plan["context"] if context is None else context,
        expected_plan_sha256=qualification.digest(plan) if committed is None else committed,
        assumption="bounded_conditional_mean",
    )["result"]


@pytest.mark.parametrize("orientation", [-1, 1])
@pytest.mark.parametrize("margin", [-2, 0, 2])
def test_real_qualification_matches_rational_oracle_all_paths(orientation, margin):
    plan, pairs = fixture_plan(7)
    plan["axes"][0].update(high=3, orientation=orientation, target=margin)
    for path in product((-3, 0, 3), repeat=len(pairs)):
        rational = [Fraction(1, 2), Fraction(1, 2)]
        rounded = [Fraction(1, 2), Fraction(1, 2)]
        first = None
        total = 0
        for i, (row, sign) in enumerate(zip(pairs, path, strict=True), 1):
            row["values"]["score"] = [max(0, -sign), max(0, sign)]
            delta = orientation * sign
            total += delta
            for branch, divisor in enumerate((12, 6)):
                rational[branch] *= 1 + Fraction(delta - margin, divisor)
                rounded[branch] = Fraction(
                    floor(rounded[branch] * (1 + Fraction(delta - margin, divisor)) * 2**64), 2**64
                )
                assert rounded[branch] <= rational[branch]
            if first is None and sum(rounded) >= 5:
                first = i
        actual = evaluate(plan, pairs)
        axis = actual["axes"]["score"]
        assert axis["seen"] == 7 and axis["missing"] == 0 and axis["sum_delta"] == total
        assert axis["w"] == [int(w * 2**64) for w in rounded]
        assert axis["crossed_at"] == first
        assert actual["decision"] == ("INSUFFICIENT" if first is None else "QUALIFIED")
        assert actual["authorizes_action"] is False


def test_real_optional_stopping_with_dependent_axes_uses_union_budget():
    plan, pairs = fixture_plan(10)
    plan["mode"] = "canary"
    plan["axes"][0]["alpha"] = 100000
    plan["axes"].append(plan["axes"][0] | {"id": "same_data", "alpha": 100000})
    crossed = 0
    for path in product((-1, 1), repeat=len(pairs)):
        for pair, sign in zip(pairs, path, strict=True):
            values = [int(sign < 0), int(sign > 0)]
            pair["values"] = {"score": values, "same_data": values}
        result = evaluate(plan, pairs)
        crossed += result["decision"] == "HALT_STATISTICAL"
        assert result["axes"]["score"] == result["axes"]["same_data"]
    assert Fraction(crossed, 2**10) <= Fraction(1, 5)


def test_precommitted_context_and_critical_veto_after_crossing():
    from backend.qualification import digest

    plan, pairs = fixture_plan()
    commitment = digest(plan)
    expected = deepcopy(plan["context"])
    assert evaluate(plan, pairs)["decision"] == "QUALIFIED"
    for key in expected:
        changed = deepcopy(plan)
        changed["context"][key] = digest(["changed", key])
        with pytest.raises(ValueError):
            evaluate(changed, pairs, context=expected, committed=commitment)
    for key, value in (
        ("target", -1),
        ("alpha", 300000),
        ("scope", "foreign"),
        ("orientation", -1),
        ("high", 2),
    ):
        changed = deepcopy(plan)
        changed["axes"][0][key] = value
        with pytest.raises(ValueError):
            evaluate(changed, pairs, context=expected, committed=commitment)
    for verdict, decision in (("fail", "BLOCK_CRITICAL"), ("unresolved", "HOLD_UNRESOLVED")):
        changed = deepcopy(pairs)
        changed[-1]["critical"]["permission"][1] = verdict
        assert evaluate(plan, changed)["decision"] == decision
    changed = deepcopy(pairs)
    changed[-1]["values"]["score"][1] = None
    assert evaluate(plan, changed)["decision"] == "HOLD_UNRESOLVED"
