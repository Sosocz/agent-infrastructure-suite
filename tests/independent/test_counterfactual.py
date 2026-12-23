from fractions import Fraction
from itertools import product
from random import Random

import pytest
from pydantic import ValidationError

from backend.engines.counterfactual import (
    BinaryIdentification,
    CausalModel,
    evaluate_scm,
    identify_binary,
)


def binary(parent, outputs=("0", "1")):
    return {
        "domain": ["0", "1"],
        "parents": [parent],
        "rows": [{"when": [str(i)], "value": v} for i, v in enumerate(outputs)],
    }


def confounded(causal):
    return CausalModel(
        exogenous={"u": ["0", "1"]},
        variables={"x": binary("u"), "y": binary("x" if causal else "u")},
        worlds=[{"values": {"u": str(i)}, "weight": 1} for i in range(2)],
        evidence={"x": "0"},
        intervention={"x": "1"},
        query={"y": "1"},
    )


def test_same_observational_law_different_interventions_and_counterfactuals():
    causal = evaluate_scm(confounded(True))
    confounding = evaluate_scm(confounded(False))
    assert causal["natural"] == confounding["natural"]
    assert causal["observational"] == confounding["observational"]
    assert causal["intervention_as_observation"] == confounding["intervention_as_observation"]
    assert (
        causal["interventional"]["probability"] == "1"
        and confounding["interventional"]["probability"] == "1/2"
    )
    assert (
        causal["counterfactual"]["probability"] == "1"
        and confounding["counterfactual"]["probability"] == "0"
    )
    assert causal["conditional_change_probability"]["y"]["probability"] == "1"
    assert confounding["conditional_change_probability"]["y"]["probability"] == "0"


def test_random_acyclic_binary_models_against_truth_table_oracle():
    rng = Random(92)
    for _ in range(100):
        assignments = list(product(("0", "1"), repeat=2))
        functions = [{p: rng.choice(["0", "1"]) for p in assignments} for _ in range(3)]

        def equation(parents, fn):
            return {
                "domain": ["0", "1"],
                "parents": parents,
                "rows": [{"when": p, "value": v} for p, v in fn.items()],
            }

        weights = [rng.randint(1, 9) for _ in assignments]
        spec = CausalModel(
            exogenous={"u": ["0", "1"], "v": ["0", "1"]},
            variables={
                "x": equation(["u", "v"], functions[0]),
                "y": equation(["x", "u"], functions[1]),
                "z": equation(["y", "v"], functions[2]),
            },
            worlds=[
                {"values": {"u": u, "v": v}, "weight": w}
                for (u, v), w in zip(assignments, weights, strict=True)
            ],
            evidence={"x": "0"},
            intervention={"x": "1"},
            query={"z": "1"},
        )
        factual = []
        modified = []
        for u, v in assignments:
            x = functions[0][u, v]
            y = functions[1][x, u]
            factual.append((x, functions[2][y, v]))
            modified.append(functions[2][functions[1]["1", u], v])
        got = evaluate_scm(spec)
        total = sum(weights)
        evid = sum(w for (x, _), w in zip(factual, weights, strict=True) if x == "0")
        do_count = sum(w for z, w in zip(modified, weights, strict=True) if z == "1")
        cf = sum(
            w
            for (x, _), z, w in zip(factual, modified, weights, strict=True)
            if x == "0" and z == "1"
        )
        assert Fraction(got["interventional"]["probability"]) == Fraction(do_count, total)
        assert got["counterfactual"]["probability"] == (str(Fraction(cf, evid)) if evid else None)


def test_impossible_evidence_and_interventions_on_descendants():
    raw = confounded(True).model_dump()
    raw["evidence"] = {"x": "0", "y": "1"}
    got = evaluate_scm(CausalModel.model_validate(raw))
    assert got["counterfactual"]["status"] == "zero_conditioning_mass"
    assert (
        got["counterfactual"]["probability"] is None and got["interventional"]["probability"] == "1"
    )
    raw["intervention"] = {"x": "1", "y": "0"}
    assert evaluate_scm(CausalModel.model_validate(raw))["interventional"]["probability"] == "0"
    raw["variables"]["y"]["rows"].pop()
    with pytest.raises(ValidationError):
        CausalModel.model_validate(raw)
    raw = confounded(True).model_dump()
    raw["variables"]["x"]["parents"] = ["y"]
    with pytest.raises(ValidationError):
        CausalModel.model_validate(raw)


def test_binary_bounds_sharp_against_all_unit_counterfactual_completions():
    rng = Random(92)
    for _ in range(30):
        cells = [(x, y) for x, y in product((0, 1), repeat=2) for _ in range(rng.randint(0, 2))]
        if not cells:
            continue
        masses = {f"x{x}_y{y}": cells.count((x, y)) for x, y in product((0, 1), repeat=2)}
        for assumption in ("unrestricted", "nondecreasing", "nonincreasing"):
            effects = []
            risks0 = []
            risks1 = []
            for missing in product((0, 1), repeat=len(cells)):
                # Factual y is held fixed and the other potential outcome varies.
                pairs = [
                    (y, v) if x == 0 else (v, y) for (x, y), v in zip(cells, missing, strict=True)
                ]
                if assumption == "nondecreasing" and any(a > b for a, b in pairs):
                    continue
                if assumption == "nonincreasing" and any(a < b for a, b in pairs):
                    continue
                risks0.append(Fraction(sum(a for a, b in pairs), len(cells)))
                risks1.append(Fraction(sum(b for a, b in pairs), len(cells)))
                effects.append(risks1[-1] - risks0[-1])
            got = identify_binary(BinaryIdentification(masses=masses, monotonicity=assumption))
            for k, values in (
                ("risk_if_0", risks0),
                ("risk_if_1", risks1),
                ("average_treatment_effect", effects),
            ):
                assert Fraction(got[k]["lower"]) == min(values) and Fraction(
                    got[k]["upper"]
                ) == max(values)


def test_observed_association_does_not_identify_effect():
    spec = BinaryIdentification(
        masses={"x0_y0": 50, "x0_y1": 0, "x1_y0": 0, "x1_y1": 50},
        counterfactual_given={
            "factual_treatment": False,
            "factual_outcome": False,
            "intervention": True,
        },
    )
    result = identify_binary(spec)
    assert result["observational_difference"] == "1"
    assert result["average_treatment_effect"] == {
        "lower": "0",
        "upper": "1",
        "point_identified": False,
    }
    assert (
        result["counterfactual_given"]["lower"] == "0"
        and result["counterfactual_given"]["upper"] == "1"
    )
