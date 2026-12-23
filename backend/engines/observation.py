"""Finite joint-law value of information, using the Astra V4 Bellman recurrence."""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from typing import Annotated

from pydantic import Field, model_validator

from backend.schemas import Id, Input

Amount = Annotated[int, Field(strict=True, ge=0, le=10**9)]
Weight = Annotated[int, Field(strict=True, ge=1, le=10**9)]


class World(Input):
    name: Id
    weight: Weight
    losses: dict[Id, Amount] = Field(min_length=1, max_length=16)
    outcomes: dict[Id, Id] = Field(max_length=16)


class ObservationPlan(Input):
    unit: Id
    worlds: list[World] = Field(min_length=1, max_length=128)
    costs: dict[Id, Weight] = Field(max_length=16)
    budget: Amount
    horizon: Annotated[int, Field(strict=True, ge=0, le=4)]
    max_states: Annotated[int, Field(strict=True, ge=1, le=65536)] = 65536

    @model_validator(mode="after")
    def consistent_worlds(self):
        if len({w.name for w in self.worlds}) != len(self.worlds):
            raise ValueError("duplicate_world")
        actions = self.worlds[0].losses.keys()
        if any(
            w.losses.keys() != actions or w.outcomes.keys() != self.costs.keys()
            for w in self.worlds
        ):
            raise ValueError("inconsistent_worlds")
        return self


@dataclass(frozen=True)
class Plan:
    risk: Fraction
    cost: Fraction
    worst_cost: int
    tree: dict


class ObservationLimit(Exception):
    pass


def plan_observations(spec: ObservationPlan):
    """Minimize expected terminal loss plus observation cost, under a path-wise cap.

    Worlds and all observation outcomes form a caller-supplied joint distribution.
    They establish no real-world probabilities, permissions or factual evidence.
    All loss and cost values must share one declared unit.
    """
    worlds = spec.worlds
    actions = sorted(worlds[0].losses)
    visited = 0

    def mass(support):
        return sum(worlds[i].weight for i in support)

    def stop(support):
        action = min(
            actions, key=lambda a: (sum(worlds[i].weight * worlds[i].losses[a] for i in support), a)
        )
        loss = sum(worlds[i].weight * worlds[i].losses[action] for i in support)
        return Plan(
            Fraction(loss, mass(support)), Fraction(0), 0, {"type": "decision", "name": action}
        )

    @lru_cache(None)
    def best(support, available, remaining, budget):
        nonlocal visited
        visited += 1
        if visited > spec.max_states:
            raise ObservationLimit
        chosen = stop(support)
        if not remaining:
            return chosen
        population = mass(support)
        for test in available:
            fee = spec.costs[test]
            if fee > budget:
                continue
            groups = defaultdict(list)
            for i in support:
                groups[worlds[i].outcomes[test]].append(i)
            futures = {}
            risk, cost, worst = Fraction(0), Fraction(fee), 0
            for outcome, indices in sorted(groups.items()):
                child = best(
                    tuple(indices),
                    tuple(t for t in available if t != test),
                    remaining - 1,
                    budget - fee,
                )
                probability = Fraction(mass(indices), population)
                risk += probability * child.risk
                cost += probability * child.cost
                worst = max(worst, child.worst_cost)
                futures[outcome] = child.tree
            candidate = Plan(
                risk, cost, fee + worst, {"type": "observe", "name": test, "by_result": futures}
            )
            if (candidate.risk + candidate.cost, candidate.cost) < (
                chosen.risk + chosen.cost,
                chosen.cost,
            ):
                chosen = candidate
        return chosen

    support = tuple(range(len(worlds)))
    baseline = stop(support)
    perfect = Fraction(sum(w.weight * min(w.losses.values()) for w in worlds), mass(support))
    result = {
        "model": "finite_joint_decision_v1",
        "scope": "declared_finite_joint_distribution",
        "unit": spec.unit,
        "can_execute": False,
        "prior_risk": str(baseline.risk),
        "prior_best_decision": baseline.tree["name"],
        "expected_loss_by_decision": {
            action: str(Fraction(sum(w.weight * w.losses[action] for w in worlds), mass(support)))
            for action in actions
        },
        "perfect_information_value": str(baseline.risk - perfect),
        "path_budget": spec.budget,
        "horizon": spec.horizon,
    }
    try:
        chosen = best(support, tuple(sorted(spec.costs)), spec.horizon, spec.budget)
    except ObservationLimit:
        return result | {"status": "state_limit", "states": spec.max_states, "tree": None}
    return result | {
        "status": "optimal",
        "states": visited,
        "risk_after": str(chosen.risk),
        "expected_test_cost": str(chosen.cost),
        "max_test_cost": chosen.worst_cost,
        "net_information_value": str(baseline.risk - chosen.risk - chosen.cost),
        "tree": chosen.tree,
    }
