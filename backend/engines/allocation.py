"""Integer stratified observation allocation under an explicit monetary-free cost budget."""

from fractions import Fraction
from heapq import heappop, heappush
from typing import Annotated

from pydantic import Field, model_validator

from backend.schemas import Id, Input

PPM = 1_000_000


class Stratum(Input):
    weight: Annotated[int, Field(strict=True, ge=1, le=PPM)]
    current: Annotated[int, Field(strict=True, ge=0, le=10_000)]
    maximum: Annotated[int, Field(strict=True, ge=1, le=10_000)]
    unit_cost: Annotated[int, Field(strict=True, ge=1, le=10**9)]
    variance_upper_ppm: Annotated[int, Field(strict=True, ge=0, le=250_000)] = 250_000

    @model_validator(mode="after")
    def capacity(self):
        if self.current > self.maximum:
            raise ValueError("current_exceeds_maximum")
        return self


class Allocation(Input):
    unit: Id
    strata: dict[Id, Stratum] = Field(min_length=1, max_length=64)
    budget: Annotated[int, Field(strict=True, ge=0, le=10**9)]
    max_transitions: Annotated[int, Field(strict=True, ge=1, le=1_000_000)] = 100_000


def _gain(weight, count):
    return Fraction(weight, count * (count + 1))


def _greedy(strata, start, weights, budget):
    """Feasible integer allocation and exact lower bound from fractional knapsack."""
    counts = dict(start)
    full_cost = sum((s.maximum - start[k]) * s.unit_cost for k, s in strata.items() if weights[k])
    if full_cost <= budget:
        counts = {k: s.maximum if weights[k] else start[k] for k, s in strata.items()}
        score = sum(Fraction(weights[k], n) for k, n in counts.items())
        return counts, score, score
    score = sum(Fraction(weights[k], n) for k, n in counts.items())
    heap = []

    def push(k):
        if counts[k] < strata[k].maximum and weights[k]:
            heappush(heap, (-_gain(weights[k], counts[k]) / strata[k].unit_cost, k))

    for k in counts:
        push(k)
    lower = None
    while heap and budget:
        negative_ratio, k = heappop(heap)
        cost = strata[k].unit_cost
        if cost > budget:
            if lower is None:
                # The remaining fractional item can consume all residual budget.
                # Marginal ratios decrease along every stratum, so this is a
                # fractional relaxation of the remaining integer allocation.
                lower = score + negative_ratio * budget
            continue
        score -= _gain(weights[k], counts[k])
        budget -= cost
        counts[k] += 1
        push(k)
    return counts, score, score if lower is None else lower


def _dynamic(strata, start, weights, budget, limit):
    """Pareto-pruned multiple-choice knapsack; every retained score is rational."""
    states = {0: (Fraction(0), ())}
    transitions = 0
    for k, cell in strata.items():
        options = [
            (i * cell.unit_cost, Fraction(weights[k], start[k] + i), start[k] + i)
            for i in range(min(cell.maximum - start[k], budget // cell.unit_cost) + 1)
        ]
        next_states = {}
        for spent, (score, counts) in states.items():
            for cost, component, count in options:
                total = spent + cost
                if total > budget:
                    break
                transitions += 1
                if transitions > limit:
                    return None, transitions - 1
                candidate = score + component, (*counts, count)
                if total not in next_states or candidate < next_states[total]:
                    next_states[total] = candidate
        states = {}
        best = None
        for spent, pair in sorted(next_states.items()):
            if best is None or pair[0] < best:
                states[spent] = pair
                best = pair[0]
    _, (score, counts) = min(states.items(), key=lambda row: (row[1][0], row[0], row[1][1]))
    return (dict(zip(strata, counts, strict=True)), score), transitions


def allocate(spec: Allocation):
    """Minimize a design variance upper bound, given fixed sample sizes and unit costs.

    Objective: sum_h (w_h / sum w)^2 * variance_upper_h / n_h.
    Every stratum needs at least one unit. Existing counts are sunk costs.
    The result proposes counts only; validity of subsequent inference still
    depends on the sampling and variance assumptions.
    """
    strata = dict(sorted(spec.strata.items()))
    start = {k: max(1, s.current) for k, s in strata.items()}
    mandatory = sum((start[k] - s.current) * s.unit_cost for k, s in strata.items())
    common = {
        "model": "stratified_variance_allocation_v1",
        "unit": spec.unit,
        "budget": spec.budget,
        "mandatory_cost": mandatory,
        "can_execute": False,
    }
    if mandatory > spec.budget:
        return common | {
            "status": "infeasible",
            "reason": "one_unit_per_stratum",
            "allocation": None,
        }
    weights = {k: s.weight**2 * s.variance_upper_ppm for k, s in strata.items()}
    normalization = PPM * sum(s.weight for s in strata.values()) ** 2
    residual = spec.budget - mandatory
    counts, score, lower = _greedy(strata, start, weights, residual)
    transitions = 0
    if len({s.unit_cost for s in strata.values()}) == 1:
        status, method, lower = "optimal", "equal_cost_marginals", score
    elif score == lower:
        status, method = "optimal", "fractional_certificate"
    else:
        result, transitions = _dynamic(strata, start, weights, residual, spec.max_transitions)
        if result is None:
            status, method = "bounded", "integer_greedy_fractional_lower_bound"
        else:
            counts, score = result
            status, method, lower = "optimal", "pareto_dynamic_program", score
    spent = sum((counts[k] - s.current) * s.unit_cost for k, s in strata.items())
    return common | {
        "status": status,
        "method": method,
        "allocation": {
            k: {"final": counts[k], "additional": counts[k] - s.current} for k, s in strata.items()
        },
        "spent": spent,
        "remaining": spec.budget - spent,
        "variance_upper": str(score / normalization),
        "optimal_variance_lower_bound": str(lower / normalization),
        "optimality_gap": str((score - lower) / normalization),
        "transitions": transitions,
        "assumptions": [
            "independent_units_and_strata_at_fixed_sample_sizes",
            "declared_variance_upper_bounds_hold",
            "constant_integer_unit_costs_and_capacity",
            "design_score_not_an_adaptive_confidence_interval",
        ],
    }
