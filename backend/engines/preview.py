"""Preview changes to a declared dependency graph, without performing any action.

Run with python -m backend.engines.preview < request.json
"""

import json
import sys
from typing import Annotated

from pydantic import ConfigDict, Field, model_validator

from backend.engines.transfers import order
from backend.schemas import Id, Input, Money

Names = Annotated[list[Id], Field(max_length=1024)]


class Record(Input):
    model_config = ConfigDict(strict=True, str_strip_whitespace=False)


class Resource(Record):
    version: Id
    parents: Names = Field(default_factory=list)
    cost_micros: Money


class Change(Record):
    expected: Id
    replacement: Id


class Scenario(Record):
    versions: dict[Id, Id] = Field(default_factory=dict, max_length=1024)
    unavailable: Names = Field(default_factory=list)
    revoked: Names = Field(default_factory=list)
    fail_before: Id | None = None


class Preview(Record):
    resources: dict[Id, Resource] = Field(min_length=1, max_length=1024)
    alternatives: dict[Id, Annotated[dict[Id, Change], Field(min_length=1, max_length=1024)]] = (
        Field(min_length=1, max_length=16)
    )
    authorized: Names
    budget_micros: Money
    scenarios: dict[Id, Scenario] = Field(default_factory=dict, max_length=16)

    @model_validator(mode="after")
    def validate_references(self):
        names = self.resources.keys()

        def checked(values):
            if len(set(values)) != len(values) or not set(values) <= names:
                raise ValueError("invalid_resource_reference")

        checked(self.authorized)
        if sum(len(r.parents) for r in self.resources.values()) > 8192:
            raise ValueError("too_many_dependencies")
        for r in self.resources.values():
            checked(r.parents)
        order(self.graph())
        for changes in self.alternatives.values():
            checked(changes)
            if any(c.expected == c.replacement for c in changes.values()):
                raise ValueError("unchanged_version")
        if "nominal" in self.scenarios:
            raise ValueError("reserved_scenario")
        for s in self.scenarios.values():
            checked(s.versions)
            checked(s.unavailable)
            checked(s.revoked)
            if s.fail_before is not None:
                checked([s.fail_before])
        return self

    def graph(self):
        return {key: sorted(self.resources[key].parents) for key in sorted(self.resources)}


class Impact:
    """Cache affected sets for one immutable evaluation, including partial prefixes."""

    def __init__(self, spec):
        self.graph = spec.graph()
        self.sequence = order(self.graph)
        self.cache = {frozenset(): frozenset()}

    def affected(self, roots):
        key = frozenset(roots)
        if key not in self.cache:
            found = set(key)
            for name in self.sequence:
                if not found.isdisjoint(self.graph[name]):
                    found.add(name)
            self.cache[key] = frozenset(found)
        return self.cache[key]


def simulate_scenario(spec, changes, scenario):
    return _simulate(spec, changes, scenario, Impact(spec))


def _simulate(spec, changes, scenario, impact):
    """Atomic preconditions, then ordered writes. Failure stops before a named write."""
    targets = set(changes)
    ordered = [k for k in impact.sequence if k in targets]
    denied = targets - (set(spec.authorized) - set(scenario.revoked))
    offline = targets & impact.affected(scenario.unavailable)
    conflict = {
        k
        for k, c in changes.items()
        if c.expected != scenario.versions.get(k, spec.resources[k].version)
    }
    drift = {k for k, v in scenario.versions.items() if v != spec.resources[k].version}
    stale = targets & impact.affected(drift)
    cost = sum(spec.resources[k].cost_micros for k in targets)
    blocked = bool(denied or offline or conflict or stale or cost > spec.budget_micros)
    writes = [] if blocked else ordered
    state = "blocked" if blocked else "simulated"
    if scenario.fail_before in writes:
        writes = writes[: writes.index(scenario.fail_before)]
        state = "partial" if writes else "failed"
    impacted = impact.affected(writes)
    return {
        "state": state,
        "denied": sorted(denied),
        "unavailable": sorted(offline),
        "conflicts": sorted(conflict),
        "stale_dependencies": sorted(stale),
        "over_budget": cost > spec.budget_micros,
        "planned_micros": cost,
        "applied_micros": sum(spec.resources[k].cost_micros for k in writes),
        "sequence": writes,
        "predicted_versions": {k: changes[k].replacement for k in writes},
        "recheck": sorted(impacted - set(writes)),
    }


def preview_action(spec: Preview):
    impact = Impact(spec)
    scenarios = {"nominal": Scenario(), **spec.scenarios}
    return {
        "scope": "declared_dependencies_only",
        "can_execute": False,
        "alternatives": {
            name: {label: _simulate(spec, changes, s, impact) for label, s in scenarios.items()}
            for name, changes in spec.alternatives.items()
        },
    }


if __name__ == "__main__":
    print(json.dumps(preview_action(Preview.model_validate_json(sys.stdin.buffer.read()))))
