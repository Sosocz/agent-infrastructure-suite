"""Finite Bayesian adaptive item selection under a hard per-path budget."""

from dataclasses import dataclass
from fractions import Fraction
from functools import cache, reduce
from math import exp, gcd
from typing import Annotated, Literal

from pydantic import Field, StrictBool, model_validator

from backend.schemas import Id, Input

PPM = 1_000_000
Logit = Annotated[int, Field(strict=True, ge=-8000, le=8000)]
Cost = Annotated[int, Field(strict=True, ge=1, le=10**9)]


class Ability(Input):
    ability_milli: Logit
    weight: Annotated[int, Field(strict=True, ge=1, le=10**9)]


class LogisticItem(Input):
    kind: Literal["2pl"]
    difficulty_milli: Logit
    discrimination_milli: Annotated[int, Field(strict=True, ge=1, le=4000)] = 1000
    cost: Cost


class CalibratedItem(Input):
    kind: Literal["table"]
    success_ppm: list[Annotated[int, Field(strict=True, ge=1, le=PPM - 1)]] = Field(
        min_length=2, max_length=64
    )
    cost: Cost


Item = Annotated[LogisticItem | CalibratedItem, Field(discriminator="kind")]


class AdaptiveTest(Input):
    unit: Id
    prior: list[Ability] = Field(min_length=2, max_length=64)
    items: dict[Id, Item] = Field(min_length=1, max_length=16)
    observed: dict[Id, StrictBool] = Field(default_factory=dict, max_length=16)
    budget: Annotated[int, Field(strict=True, ge=0, le=10**9)]
    horizon: Annotated[int, Field(strict=True, ge=0, le=4)]
    max_states: Annotated[int, Field(strict=True, ge=1, le=65_536)] = 65_536

    @model_validator(mode="after")
    def fixed_bank(self):
        if len({a.ability_milli for a in self.prior}) != len(self.prior):
            raise ValueError("duplicate_ability")
        if not self.observed.keys() <= self.items.keys():
            raise ValueError("unknown_observed_item")
        if any(
            isinstance(i, CalibratedItem) and len(i.success_ppm) != len(self.prior)
            for i in self.items.values()
        ):
            raise ValueError("item_grid_mismatch")
        return self


def probabilities(spec):
    """The quantized table is the exact conditional law used during planning."""
    result = {}
    for name, item in spec.items.items():
        if isinstance(item, CalibratedItem):
            result[name] = tuple(item.success_ppm)
        else:
            result[name] = tuple(
                min(
                    PPM - 1,
                    max(
                        1,
                        round(
                            PPM
                            / (
                                1
                                + exp(
                                    -item.discrimination_milli
                                    * (a.ability_milli - item.difficulty_milli)
                                    / PPM
                                )
                            )
                        ),
                    ),
                )
                for a in spec.prior
            )
    return result


def _reduce(mass):
    divisor = reduce(gcd, mass)
    return tuple(m // divisor for m in mass)


def _update(mass, row, success):
    raw = tuple(m * (p if success else PPM - p) for m, p in zip(mass, row, strict=True))
    return _reduce(raw), Fraction(sum(raw), sum(mass) * PPM)


@dataclass(frozen=True)
class Plan:
    risk: Fraction
    cost: Fraction
    worst: int
    tree: dict


class StateLimit(Exception):
    pass


def adaptive_test(spec: AdaptiveTest):
    table = probabilities(spec)
    ability = tuple(a.ability_milli for a in spec.prior)
    initial = _reduce(tuple(a.weight for a in spec.prior))
    for name, success in spec.observed.items():
        initial, _ = _update(initial, table[name], success)
    available = tuple(sorted(set(table) - spec.observed.keys()))

    def moments(mass):
        total = sum(mass)
        first = sum(m * x for m, x in zip(mass, ability, strict=True))
        second = sum(m * x * x for m, x in zip(mass, ability, strict=True))
        return Fraction(first, total * 1000), Fraction(
            total * second - first * first, total * total * PPM
        )

    def stop(mass):
        mean, variance = moments(mass)
        return Plan(
            variance,
            Fraction(0),
            0,
            {"stop": True, "posterior_mean": str(mean), "posterior_variance": str(variance)},
        )

    def branches(mass, name):
        return tuple(_update(mass, table[name], success) for success in (False, True))

    def combine(name, branch, children):
        cost = spec.items[name].cost
        return Plan(
            sum(p * child.risk for (_, p), child in zip(branch, children, strict=True)),
            cost + sum(p * child.cost for (_, p), child in zip(branch, children, strict=True)),
            cost + max(child.worst for child in children),
            {"item": name, "cost": cost, "failure": children[0].tree, "success": children[1].tree},
        )

    def key(plan):
        return plan.risk, plan.cost, plan.tree.get("item", "")

    states = 0

    @cache
    def solve(mass, names, budget, horizon):
        nonlocal states
        states += 1
        if states > spec.max_states:
            raise StateLimit
        best = stop(mass)
        if horizon:
            for name in names:
                cost = spec.items[name].cost
                if cost > budget:
                    continue
                branch = branches(mass, name)
                rest = tuple(n for n in names if n != name)
                children = tuple(solve(m, rest, budget - cost, horizon - 1) for m, _ in branch)
                candidate = combine(name, branch, children)
                if key(candidate) < key(best):
                    best = candidate
        return best

    def greedy(mass, names, budget, horizon):
        best = stop(mass)
        if not horizon:
            return best
        chosen = None
        for name in names:
            cost = spec.items[name].cost
            if cost > budget:
                continue
            branch = branches(mass, name)
            candidate = combine(name, branch, tuple(stop(m) for m, _ in branch))
            if key(candidate) < key(best):
                best, chosen = candidate, (name, branch)
        if chosen is None:
            return best
        name, branch = chosen
        rest = tuple(n for n in names if n != name)
        children = tuple(
            greedy(m, rest, budget - spec.items[name].cost, horizon - 1) for m, _ in branch
        )
        return combine(name, branch, children)

    classical = greedy(initial, available, spec.budget, spec.horizon)
    try:
        plan = solve(initial, available, spec.budget, spec.horizon)
        status = "optimal"
    except StateLimit:
        plan, status = classical, "bounded"
    finally:
        solve.cache_clear()
    mean, variance = moments(initial)
    return {
        "model": "finite_irt_adaptive_v1",
        "status": status,
        "unit": spec.unit,
        "posterior": [
            {"ability_milli": a, "mass": str(Fraction(m, sum(initial)))}
            for a, m in zip(ability, initial, strict=True)
        ],
        "posterior_mean": str(mean),
        "posterior_variance": str(variance),
        "expected_terminal_variance": str(plan.risk),
        "optimal_variance_lower_bound": str(plan.risk if status == "optimal" else Fraction(0)),
        "greedy_terminal_variance": str(classical.risk),
        "expected_cost": str(plan.cost),
        "worst_cost": plan.worst,
        "policy": plan.tree,
        "states": min(states, spec.max_states),
        "success_ppm": table,
        "assumptions": [
            "one_dimensional_declared_ability_prior",
            "conditionally_independent_item_responses",
            "declared_quantized_item_law_and_fixed_costs",
            "nonrepeatable_items",
            "posterior_is_model_based_not_frequentist_coverage",
        ],
        "can_execute": False,
    }
