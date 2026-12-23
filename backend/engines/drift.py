"""Exact finite replay of a fixed betting mixture for a conditional success floor."""

from fractions import Fraction
from typing import Annotated

from pydantic import Field, model_validator

from backend.schemas import Id, Input

InteriorPpm = Annotated[int, Field(strict=True, ge=1, le=999999)]


class Observation(Input):
    unit: Id
    outcome: Annotated[bool, Field(strict=True)] | None


class Drift(Input):
    target_ppm: InteriorPpm
    risk_ppm: InteriorPpm
    observations: list[Observation] = Field(max_length=512)

    @model_validator(mode="after")
    def distinct_units(self):
        if len({event.unit for event in self.observations}) != len(self.observations):
            raise ValueError("duplicate_unit")
        return self


def assess(spec: Drift):
    """Test E[X_t | observed past] >= target for one predeclared observation stream.

    For each fixed c in (1/4, 1/2, 3/4), lambda=c/(1-target).
    Factor 1+lambda*(target-X_t) is nonnegative with conditional expectation
    at most one under the null. Products and their equal mixture are test
    supermartingales starting at one. Ville bounds the probability of any
    crossing of 1/alpha by alpha, under the listed assumptions.
    """
    target = Fraction(spec.target_ppm, 1000000)
    alpha = Fraction(spec.risk_ppm, 1000000)
    stakes = (Fraction(1, 4), Fraction(1, 2), Fraction(3, 4))
    capital = [Fraction(1)] * len(stakes)
    current = peak = Fraction(1)
    first = None
    counted = 0
    for event in spec.observations:
        if event.outcome is None:
            continue
        counted += 1
        for i, stake in enumerate(stakes):
            factor = 1 - stake if event.outcome else 1 + stake * target / (1 - target)
            capital[i] *= factor
        current = sum(capital) / len(capital)
        peak = max(peak, current)
        if first is None and current * alpha >= 1:
            first = {"unit": event.unit, "counted_index": counted}
    return {
        "model": "fixed_conditional_floor_betting_v1",
        "scope": "one_predeclared_observed_stream",
        "target_ppm": spec.target_ppm,
        "risk_ppm": spec.risk_ppm,
        "counted": counted,
        "missing": len(spec.observations) - counted,
        "e_value": str(current),
        "max_e_value": str(peak),
        "anytime_p_upper": str(min(Fraction(1), 1 / peak)),
        "first_crossing": first,
        "alert": first is not None,
        "can_execute": False,
        "assumptions": [
            "target_and_risk_fixed_before_observation",
            "conditional_success_mean_at_least_target_under_null",
            "predictable_inclusion_of_counted_observations",
            "one_fixed_outcome_per_distinct_unit",
            "single_stream_without_posthoc_resets_or_selection",
        ],
    }
