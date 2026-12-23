from collections import defaultdict
from fractions import Fraction
from itertools import product
from random import Random

import pytest

from backend.engines.pulse_mission import Mission, evaluate_mission, measure


def plan(budget=24, target=500000):
    return Mission(
        request_id="mission",
        mission_sha256="a" * 64,
        target_ppm=target,
        risk_ppm=100000,
        budget=budget,
        unit="units",
        requirements={
            "a": {
                "trial_id": "b" * 64,
                "arm": "model",
                "stratum": "a",
                "minimum_ppm": 0,
                "unit_cost": 1,
            },
            "b": {
                "trial_id": "b" * 64,
                "arm": "model",
                "stratum": "b",
                "minimum_ppm": 0,
                "unit_cost": 1,
            },
        },
    )


def test_frechet_bounds_cover_arbitrary_joint_laws():
    rng = Random(89)
    for _ in range(100):
        mass = {bits: rng.randint(0, 100) for bits in product((False, True), repeat=2)}
        total = sum(mass.values())
        marginals = [
            Fraction(sum(w for bits, w in mass.items() if bits[i]), total) for i in range(2)
        ]
        actual = Fraction(mass[True, True], total)
        cells = {
            k: {
                "lower_ppm": int(p * 1000000),
                "upper_ppm": -(-p.numerator * 1000000 // p.denominator),
                "units": 1,
                "unknown": 0,
                "horizon": 12,
            }
            for k, p in zip(("a", "b"), marginals, strict=True)
        }
        got = evaluate_mission(plan(), cells, Fraction(100000))
        assert got["joint_lower_ppm"] <= actual * 1000000 <= got["joint_upper_ppm"]


@pytest.mark.parametrize("use_probe_model", [False, True])
def test_adaptive_global_filtration_exact_first_exit_probability(use_probe_model):
    # Different cells are sampled in response to past outcomes. The DP follows
    # only the next cell named by the actual policy and uses exact path mass.
    probs = (Fraction(1, 10), Fraction(9, 10))
    spec = plan()
    if use_probe_model:
        # Deliberately misspecified response law; it changes only selection.
        spec = Mission.model_validate(
            spec.model_dump()
            | {
                "probe_model": {
                    "prior": [
                        {"ability_milli": -1000, "weight": 1},
                        {"ability_milli": 1000, "weight": 1},
                    ],
                    "success_ppm": {"a": [300000, 700000], "b": [100000, 990000]},
                }
            }
        )
    horizon = 12
    cells = {
        (n, s): measure(["success"] * s + ["failure"] * (n - s), Fraction(50000), horizon)
        for n in range(horizon + 1)
        for s in range(n + 1)
    }
    active = {(0, 0, 0, 0): Fraction(1)}
    exited = Fraction(0)
    finished = Fraction(0)
    for _ in range(2 * horizon + 1):
        following = defaultdict(Fraction)
        for state, mass in active.items():
            observed = {"a": cells[state[0], state[1]], "b": cells[state[2], state[3]]}
            if any(
                not c["lower_ppm"] <= p * 1000000 <= c["upper_ppm"]
                for c, p in zip(observed.values(), probs, strict=True)
            ):
                exited += mass
                continue
            result = evaluate_mission(spec, observed, Fraction(100000))
            if result["decision"] != "continue":
                finished += mass
                continue
            chosen = 0 if result["next_cell"] == "a" else 1
            for outcome, p in ((0, 1 - probs[chosen]), (1, probs[chosen])):
                successor = list(state)
                successor[2 * chosen] += 1
                successor[2 * chosen + 1] += outcome
                following[tuple(successor)] += mass * p
        active = following
    assert not active and exited + finished == 1
    assert 0 < exited <= Fraction(1, 10)


def test_budget_stop_resolves_existing_unknowns_without_new_units():
    spec = plan(budget=2)
    pending = measure(["pending"], Fraction(50000), 12)
    got = evaluate_mission(spec, {"a": pending, "b": pending}, Fraction(100000))
    assert got["decision"] == "resolve_evidence" and got["stop_new_observations"]
    assert got["resolve_evidence"] == ["a", "b"] and got["next_cell"] is None
