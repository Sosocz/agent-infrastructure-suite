"""Prospective conjunction qualification and budget-aware sequential stopping advice."""

from fractions import Fraction
from math import exp, fsum, log, log1p, nextafter
from typing import Annotated

from pydantic import Field, StrictBool, model_validator

from backend.engines import pulse_trial
from backend.engines.allocation import Allocation, allocate
from backend.engines.psychometrics import Ability
from backend.schemas import Digest, Id, Input

PPM = 1_000_000
Ppm = Annotated[int, Field(strict=True, ge=0, le=PPM)]


class Requirement(Input):
    trial_id: Digest
    arm: Id
    stratum: Id
    minimum_ppm: Ppm
    unit_cost: Annotated[int, Field(strict=True, ge=1, le=10**9)]
    priority_weight: Annotated[int, Field(strict=True, ge=1, le=PPM)] = 1
    require_verified: StrictBool = True


class ProbeModel(Input):
    prior: list[Ability] = Field(min_length=2, max_length=64)
    success_ppm: dict[
        Id,
        Annotated[
            list[Annotated[int, Field(strict=True, ge=1, le=PPM - 1)]],
            Field(min_length=2, max_length=64),
        ],
    ] = Field(min_length=1, max_length=16)


class Mission(Input):
    request_id: Id
    mission_sha256: Digest
    requirements: dict[Id, Requirement] = Field(min_length=1, max_length=16)
    target_ppm: Ppm
    risk_ppm: Annotated[int, Field(strict=True, ge=1, le=500_000)]
    budget: Annotated[int, Field(strict=True, ge=0, le=10**9)]
    unit: Id
    probe_model: ProbeModel | None = None

    @model_validator(mode="after")
    def distinct_cells(self):
        cells = {(r.trial_id, r.arm, r.stratum) for r in self.requirements.values()}
        if len(cells) != len(self.requirements):
            raise ValueError("duplicate_trial_cell")
        if self.probe_model is not None:
            grid = self.probe_model.prior
            if (
                len({p.ability_milli for p in grid}) != len(grid)
                or self.probe_model.success_ppm.keys() != self.requirements.keys()
                or any(len(row) != len(grid) for row in self.probe_model.success_ppm.values())
            ):
                raise ValueError("invalid_probe_model_grid")
        return self


def cell_risk(trial):
    return Fraction(trial["risk_ppm"], 2 * len(trial["arms"]) * len(trial["strata"]))


def measure(outcomes, risk_ppm, horizon):
    alpha = nextafter(float(risk_ppm / PPM), 0.0)
    n = len(outcomes)
    sure, failures = outcomes.count("success"), outcomes.count("failure")
    low, high = pulse_trial.anytime_interval(sure, n - failures, n, alpha)
    return {
        "units": n,
        "successes": sure,
        "failures": failures,
        "unknown": n - sure - failures,
        "lower_ppm": low,
        "upper_ppm": high,
        "horizon": horizon,
    }


def probe_scores(model, cells):
    """One-step expected posterior variance reduction for each candidate cell.

    This is selection advice only. A misspecified latent model does not affect
    the separate confidence sequences, provided chosen-cell outcomes still obey
    their declared conditional means given the global past.
    """
    logs = [log(a.weight) for a in model.prior]
    rates = {k: [p / PPM for p in row] for k, row in model.success_ppm.items()}
    for k, row in rates.items():
        s, f = cells[k]["successes"], cells[k]["failures"]
        for i, p in enumerate(row):
            logs[i] += s * log(p) + f * log1p(-p)
    top = max(logs)
    masses = [exp(x - top) for x in logs]
    total = fsum(masses)
    posterior = [m / total for m in masses]
    grid = [a.ability_milli / 1000 for a in model.prior]
    mean = fsum(p * x for p, x in zip(posterior, grid, strict=True))
    scores = {}
    for k, row in rates.items():
        probability = fsum(m * p for m, p in zip(posterior, row, strict=True))
        covariance = fsum(
            m * (x - mean) * (p - probability) for m, x, p in zip(posterior, grid, row, strict=True)
        )
        scores[k] = covariance**2 / (probability * (1 - probability))
    return scores


def evaluate_mission(spec: Mission, cells, risk_ppm: Fraction):
    """Combine simultaneous marginal bounds without assuming event independence."""
    if set(cells) != set(spec.requirements) or not 0 < risk_ppm <= spec.risk_ppm:
        raise ValueError("invalid_mission_cells")
    if any(
        not 0 <= c["lower_ppm"] <= c["upper_ppm"] <= PPM
        or not 0 <= c["unknown"] <= c["units"] <= c["horizon"] <= 10_000
        for c in cells.values()
    ):
        raise ValueError("invalid_mission_bounds")
    low = max(0, sum(c["lower_ppm"] for c in cells.values()) - (len(cells) - 1) * PPM)
    high = min(c["upper_ppm"] for c in cells.values())
    qualified = low >= spec.target_ppm and all(
        cells[k]["lower_ppm"] >= r.minimum_ppm for k, r in spec.requirements.items()
    )
    rejected = high < spec.target_ppm or any(
        cells[k]["upper_ppm"] < r.minimum_ppm for k, r in spec.requirements.items()
    )
    spent = sum(cells[k]["units"] * r.unit_cost for k, r in spec.requirements.items())
    remaining = max(0, spec.budget - spent)
    available = [
        k
        for k, r in spec.requirements.items()
        if cells[k]["units"] < cells[k]["horizon"] and r.unit_cost <= remaining
    ]
    pending = sorted(k for k, c in cells.items() if c["unknown"])
    allocation = None
    next_cell = None
    information = None
    if spent > spec.budget:
        decision = "budget_exceeded"
    elif qualified:
        decision = "qualified"
    elif rejected:
        decision = "below_target"
    elif available:
        decision = "continue"
        strata = {
            k: {
                "weight": r.priority_weight,
                "current": cells[k]["units"],
                "maximum": cells[k]["horizon"],
                "unit_cost": r.unit_cost,
            }
            for k, r in spec.requirements.items()
        }
        allocation = allocate(Allocation(unit=spec.unit, strata=strata, budget=remaining))
        proposed = allocation["allocation"] or {}
        permitted = [k for k in available if proposed.get(k, {}).get("additional", 0)] or available
        if spec.probe_model is not None:
            information = probe_scores(spec.probe_model, cells)
        next_cell = max(
            sorted(permitted),
            key=lambda k: (
                information[k] / spec.requirements[k].unit_cost if information is not None else 0,
                Fraction(
                    (cells[k]["upper_ppm"] - cells[k]["lower_ppm"])
                    * spec.requirements[k].priority_weight,
                    spec.requirements[k].unit_cost,
                ),
            ),
        )
    else:
        decision = "resolve_evidence" if pending else "inconclusive"
    return {
        "model": "pulse_mission_anytime_v1",
        "mission_sha256": spec.mission_sha256,
        "decision": decision,
        "stop_new_observations": decision != "continue",
        "statistically_qualified": qualified,
        "joint_lower_ppm": low,
        "joint_upper_ppm": high,
        "cells": cells,
        "risk_used_ppm": str(risk_ppm),
        "risk_used_ppm_upper": -(-risk_ppm.numerator // risk_ppm.denominator),
        "risk_budget_ppm": spec.risk_ppm,
        "spent": spent,
        "remaining": remaining,
        "budget": spec.budget,
        "allocation": allocation,
        "next_cell": next_cell,
        "model_based_variance_reduction": information,
        "resolve_evidence": pending,
        "can_execute": False,
        "advisory_only": True,
        "assumptions": [
            "mission_cells_frozen_before_attachment",
            "predictable_cell_choice_given_global_past",
            "constant_conditional_success_probability_within_each_chosen_cell",
            "correct_fixed_binary_labels_unknown_enveloped",
            "mission_marginals_match_trial_conditions",
            "joint_dependence_unrestricted_frechet_bounds",
            "union_risk_for_this_frozen_mission_only",
            "declared_counted_unit_costs_not_execution_budget_enforcement",
            "allocation_and_next_cell_are_design_advice",
            "optional_probe_model_affects_selection_only_not_confidence_bounds",
        ],
    }
