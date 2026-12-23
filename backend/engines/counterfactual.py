"""Exact counterfactual evaluation in a caller-specified finite structural causal model."""

from fractions import Fraction
from itertools import product
from math import prod
from typing import Annotated, Literal

from pydantic import Field, StrictBool, model_validator

from backend.engines.transfers import order
from backend.schemas import Id, Input

Domain = Annotated[list[Id], Field(min_length=1, max_length=16)]


class EquationRow(Input):
    when: list[Id] = Field(max_length=16)
    value: Id


class Equation(Input):
    domain: Domain
    parents: list[Id] = Field(default_factory=list, max_length=16)
    rows: list[EquationRow] = Field(min_length=1, max_length=4096)


class World(Input):
    values: dict[Id, Id] = Field(max_length=16)
    weight: Annotated[int, Field(strict=True, ge=1, le=10**9)]


class CausalModel(Input):
    exogenous: dict[Id, Domain] = Field(default_factory=dict, max_length=16)
    variables: dict[Id, Equation] = Field(min_length=1, max_length=16)
    worlds: list[World] = Field(min_length=1, max_length=256)
    evidence: dict[Id, Id] = Field(default_factory=dict, max_length=32)
    intervention: dict[Id, Id] = Field(default_factory=dict, max_length=16)
    query: dict[Id, Id] = Field(min_length=1, max_length=32)

    def domains(self):
        return self.exogenous | {k: v.domain for k, v in self.variables.items()}

    def graph(self):
        return {k: [] for k in self.exogenous} | {k: v.parents for k, v in self.variables.items()}

    @model_validator(mode="after")
    def complete_model(self):
        if self.exogenous.keys() & self.variables.keys():
            raise ValueError("ambiguous_variable")
        domains = self.domains()
        if any(len(set(d)) != len(d) for d in domains.values()):
            raise ValueError("duplicate_domain_value")
        if sum(len(v.rows) for v in self.variables.values()) > 4096:
            raise ValueError("equation_table_limit")
        for equation in self.variables.values():
            if (
                len(set(equation.parents)) != len(equation.parents)
                or not set(equation.parents) <= domains.keys()
            ):
                raise ValueError("invalid_parents")
            expected = prod(len(domains[p]) for p in equation.parents)
            if (
                len(equation.rows) != expected
                or len({tuple(r.when) for r in equation.rows}) != expected
            ):
                raise ValueError("incomplete_equation")
            for row in equation.rows:
                if (
                    len(row.when) != len(equation.parents)
                    or row.value not in equation.domain
                    or any(
                        value not in domains[parent]
                        for parent, value in zip(equation.parents, row.when, strict=True)
                    )
                ):
                    raise ValueError("invalid_equation_row")
        order(self.graph())
        assignments = set()
        for world in self.worlds:
            if world.values.keys() != self.exogenous.keys() or any(
                v not in domains[k] for k, v in world.values.items()
            ):
                raise ValueError("invalid_exogenous_world")
            assignment = tuple(sorted(world.values.items()))
            if assignment in assignments:
                raise ValueError("duplicate_exogenous_world")
            assignments.add(assignment)
        if not self.intervention.keys() <= self.variables.keys():
            raise ValueError("intervention_requires_endogenous_variable")
        for event in (self.query, self.evidence, self.intervention):
            if any(k not in domains or v not in domains[k] for k, v in event.items()):
                raise ValueError("invalid_query_value")
        return self


def evaluate_scm(spec: CausalModel):
    """Abduct from factual evidence, replace equations, predict in the same worlds."""
    graph = spec.graph()
    names = [k for k in order(graph) if k in spec.variables]
    tables = {k: {tuple(r.when): r.value for r in v.rows} for k, v in spec.variables.items()}

    def evaluate(world, do):
        state = dict(world.values)
        for k in names:
            if k in do:
                state[k] = do[k]
            else:
                state[k] = tables[k][tuple(state[p] for p in graph[k])]
        return state

    def matches(state, event):
        return all(state[k] == v for k, v in event.items())

    def probability(hit, total):
        return {
            "status": "defined" if total else "zero_conditioning_mass",
            "probability": str(Fraction(hit, total)) if total else None,
            "matching_weight": hit,
            "conditioning_weight": total,
        }

    total = evidence_mass = observed_hit = do_hit = cf_hit = natural_hit = association_mass = (
        association_hit
    ) = 0
    changes = dict.fromkeys(names, 0)
    conditional_changes = dict.fromkeys(names, 0)
    for world in spec.worlds:
        w = world.weight
        total += w
        factual = evaluate(world, {})
        modified = evaluate(world, spec.intervention)
        factual_hit = matches(factual, spec.query)
        modified_hit = matches(modified, spec.query)
        admitted = matches(factual, spec.evidence)
        associated = matches(factual, spec.intervention)
        natural_hit += w * factual_hit
        do_hit += w * modified_hit
        if admitted:
            evidence_mass += w
            observed_hit += w * factual_hit
            cf_hit += w * modified_hit
        if associated:
            association_mass += w
            association_hit += w * factual_hit
        for k in names:
            if factual[k] != modified[k]:
                changes[k] += w
                if admitted:
                    conditional_changes[k] += w
    # A descendant path allows structural influence; the declared equations
    # and world weights determine whether the particular intervention changes it.
    potential = set(spec.intervention)
    for k in names:
        if set(graph[k]) & potential:
            potential.add(k)
    return {
        "model": "finite_scm_v1",
        "scope": "caller_declared_structural_equations_and_exogenous_law",
        "query": spec.query,
        "evidence": spec.evidence,
        "intervention": spec.intervention,
        "worlds": len(spec.worlds),
        "natural": probability(natural_hit, total),
        "observational": probability(observed_hit, evidence_mass),
        "intervention_as_observation": probability(association_hit, association_mass),
        "interventional": probability(do_hit, total),
        "counterfactual": probability(cf_hit, evidence_mass),
        "structurally_reachable": sorted(potential),
        "change_probability": {k: probability(changes[k], total) for k in names},
        "conditional_change_probability": {
            k: probability(conditional_changes[k], evidence_mass) for k in names
        },
        "assumptions": [
            "complete_acyclic_structural_equations",
            "declared_joint_exogenous_law",
            "intervention_replaces_selected_equations_only",
            "same_exogenous_world_for_factual_and_counterfactual",
            "causal_structure_assumed_not_identified_from_observations",
        ],
        "can_execute": False,
    }


Mass = Annotated[int, Field(strict=True, ge=0, le=10**9)]


class BinaryMasses(Input):
    x0_y0: Mass
    x0_y1: Mass
    x1_y0: Mass
    x1_y1: Mass


class PotentialQuery(Input):
    factual_treatment: StrictBool
    factual_outcome: StrictBool
    intervention: StrictBool


class BinaryIdentification(Input):
    masses: BinaryMasses
    monotonicity: Literal["unrestricted", "nondecreasing", "nonincreasing"] = "unrestricted"
    counterfactual_given: PotentialQuery | None = None

    @model_validator(mode="after")
    def positive_mass(self):
        if not sum(self.masses.model_dump().values()):
            raise ValueError("empty_observed_law")
        return self


def identify_binary(spec: BinaryIdentification):
    """Sharp bounds under consistency, without unconfounded treatment selection."""
    observed = {(x, y): getattr(spec.masses, f"x{x}_y{y}") for x, y in product((0, 1), repeat=2)}
    types = {}
    for x, y in observed:
        possibilities = [
            (y0, y1)
            for y0, y1 in product((0, 1), repeat=2)
            if (y0, y1)[x] == y
            and (spec.monotonicity != "nondecreasing" or y1 >= y0)
            and (spec.monotonicity != "nonincreasing" or y1 <= y0)
        ]
        types[x, y] = possibilities
    total = sum(observed.values())

    def bounds(fn):
        lower = sum(w * min(map(fn, types[cell])) for cell, w in observed.items())
        upper = sum(w * max(map(fn, types[cell])) for cell, w in observed.items())
        return {
            "lower": str(Fraction(lower, total)),
            "upper": str(Fraction(upper, total)),
            "point_identified": lower == upper,
        }

    def effect(pair):
        return pair[1] - pair[0]

    witnesses = {
        direction: [
            {
                "treatment": x,
                "observed_outcome": y,
                "weight": w,
                "potential_outcomes": choice(types[x, y], key=effect),
            }
            for (x, y), w in observed.items()
            if w
        ]
        for direction, choice in (("lower", min), ("upper", max))
    }
    n0, n1 = observed[0, 0] + observed[0, 1], observed[1, 0] + observed[1, 1]
    association = (
        str(Fraction(observed[1, 1], n1) - Fraction(observed[0, 1], n0)) if n0 and n1 else None
    )
    conditional = None
    if spec.counterfactual_given is not None:
        q = spec.counterfactual_given
        cell = (int(q.factual_treatment), int(q.factual_outcome))
        if observed[cell]:
            values = [p[int(q.intervention)] for p in types[cell]]
            conditional = {
                "status": "defined",
                "lower": str(min(values)),
                "upper": str(max(values)),
                "point_identified": min(values) == max(values),
            }
        else:
            conditional = {
                "status": "zero_conditioning_mass",
                "lower": None,
                "upper": None,
                "point_identified": False,
            }
    return {
        "model": "binary_causal_bounds_v1",
        "scope": "declared_population_joint_masses_not_sampling_intervals",
        "observational_difference": association,
        "risk_if_0": bounds(lambda p: p[0]),
        "risk_if_1": bounds(lambda p: p[1]),
        "average_treatment_effect": bounds(effect),
        "ate_endpoint_witnesses": witnesses,
        "counterfactual_given": conditional,
        "monotonicity": spec.monotonicity,
        "assumptions": [
            "binary_treatment_and_outcome",
            "well_defined_potential_outcomes_and_consistency",
            "no_cross_unit_interference",
            "declared_population_masses",
            "no_unconfoundedness_assumption",
            "monotonicity_only_if_explicitly_declared",
        ],
        "can_execute": False,
    }
