"""Read-only qualification of a precommitted bounded paired experiment.

The declared conditional-mean model is a prerequisite, not a conclusion of this module.
Reports never authorize an action or promote a release.
"""

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StrictInt, model_validator

from backend.canonical import ascii_digest
from backend.schemas import Digest, Id, Input

TICKS = 1_000_000
GRID = 1 << 64
CONTEXT = frozenset(
    {
        "baseline_release",
        "candidate_release",
        "dataset_passport",
        "experiment_vault",
        "audit_reservation",
        "sampling_design",
        "scorer",
        "runtime",
        "policy",
        "units",
    }
)
Positive = Annotated[int, Field(strict=True, ge=1, le=10**12)]
Risk = Annotated[int, Field(strict=True, ge=1, lt=TICKS)]
Metric = Annotated[int, Field(strict=True, ge=0, le=10**12)]


def digest(value):
    return ascii_digest(value)


class Axis(Input):
    model_config = ConfigDict(str_strip_whitespace=False)

    id: Id
    target: StrictInt
    high: Positive
    orientation: StrictInt
    alpha: Risk
    scope: Id

    @model_validator(mode="after")
    def bounded(self):
        if self.orientation not in (-1, 1):
            raise ValueError("invalid orientation")
        if not -self.high < self.target < self.high:
            raise ValueError("target outside bounds")
        return self


class Plan(Input):
    model_config = ConfigDict(str_strip_whitespace=False)

    id: Id
    context: dict[str, Digest]
    candidate_scope: Id
    mode: Literal["qualification", "canary"]
    alpha_cap: Risk
    min_pairs: Annotated[int, Field(strict=True, ge=1, le=512)]
    schedule: Annotated[
        list[tuple[Id, Literal["AB", "BA"], Id]], Field(min_length=1, max_length=512)
    ]
    axes: Annotated[list[Axis], Field(min_length=1, max_length=16)]
    critical: Annotated[list[Id], Field(min_length=1, max_length=16)]

    @model_validator(mode="after")
    def committed_design(self):
        if (
            set(self.context) != CONTEXT
            or self.context["baseline_release"] == self.context["candidate_release"]
        ):
            raise ValueError("invalid anchored context")
        if self.min_pairs > len(self.schedule):
            raise ValueError("minimum exceeds schedule")
        if len({s[0] for s in self.schedule}) != len(self.schedule):
            raise ValueError("duplicate sampling unit")
        if len({a.id for a in self.axes}) != len(self.axes) or len(set(self.critical)) != len(
            self.critical
        ):
            raise ValueError("duplicate axis or critical gate")
        if sum(a.alpha for a in self.axes) > self.alpha_cap:
            raise ValueError("overallocated risk")
        return self


class Pair(Input):
    model_config = ConfigDict(str_strip_whitespace=False)

    id: Id
    order: Literal["AB", "BA"]
    scope: Id
    trace: Digest
    values: dict[Id, tuple[Metric | None, Metric | None]]
    critical: dict[
        Id, tuple[Literal["pass", "fail", "unresolved"], Literal["pass", "fail", "unresolved"]]
    ]


def evaluate(
    plan,
    pairs,
    *,
    expected_context,
    expected_plan_sha256,
    assumption: Literal["bounded_conditional_mean"],
):
    """Recompute an observation report against independently retained plan anchors.

    For each null axis the caller must justify E[d_t | F_(t-1)] <= target,
    bounded observations and the precommitted design. Hashes establish binding only.
    """
    if assumption != "bounded_conditional_mean":
        raise ValueError("unsupported statistical assumption")
    plan = Plan.model_validate(plan.model_dump() if isinstance(plan, Plan) else plan)
    committed = plan.model_dump(mode="json")
    if plan.context != expected_context or digest(committed) != expected_plan_sha256:
        raise ValueError("context or precommitment mismatch")
    if type(pairs) is not list or len(pairs) > len(plan.schedule):
        raise ValueError("invalid pair count")
    observed = [Pair.model_validate(p.model_dump() if isinstance(p, Pair) else p) for p in pairs]
    state = {
        a.id: {
            "seen": 0,
            "sum_delta": 0,
            "w": [GRID // 2, GRID // 2],
            "crossed_at": None,
            "missing": 0,
        }
        for a in plan.axes
    }
    critical_failed = False
    unresolved = False
    for index, (pair, scheduled) in enumerate(zip(observed, plan.schedule), 1):
        if (pair.id, pair.order, pair.scope) != scheduled:
            raise ValueError("pair differs from committed schedule")
        axes = {a.id: a for a in plan.axes if a.scope in ("all", pair.scope)}
        if pair.values.keys() != axes.keys() or pair.critical.keys() != set(plan.critical):
            raise ValueError("incomplete axis or critical coverage")
        critical_failed |= any(candidate == "fail" for _, candidate in pair.critical.values())
        unresolved |= any("unresolved" in verdict for verdict in pair.critical.values())
        for name, (baseline, candidate) in pair.values.items():
            axis = axes[name]
            current = state[name]
            if baseline is None or candidate is None:
                current["missing"] += 1
                unresolved = True
                continue
            if max(baseline, candidate) > axis.high:
                raise ValueError("observation exceeds precommitted bound")
            delta = axis.orientation * (candidate - baseline)
            current["seen"] += 1
            current["sum_delta"] += delta
            for branch, factor in enumerate((4, 2)):
                denominator = factor * axis.high
                current["w"][branch] = (
                    current["w"][branch] * (denominator + delta - axis.target) // denominator
                )
            if (
                current["crossed_at"] is None
                and current["seen"] >= plan.min_pairs
                and sum(current["w"]) * axis.alpha >= TICKS * GRID
            ):
                current["crossed_at"] = index
    if critical_failed:
        decision = "BLOCK_CRITICAL" if plan.mode == "qualification" else "HALT_CRITICAL"
    elif unresolved:
        decision = "HOLD_UNRESOLVED"
    elif plan.mode == "qualification":
        decision = (
            "QUALIFIED"
            if all(s["crossed_at"] is not None for s in state.values())
            else "INSUFFICIENT"
        )
    else:
        decision = (
            "HALT_STATISTICAL"
            if any(s["crossed_at"] is not None for s in state.values())
            else "MONITORING"
        )
    result = {
        "decision": decision,
        "pairs": len(observed),
        "axes": state,
        "critical_failed": critical_failed,
        "unresolved": unresolved,
        "authorizes_action": False,
    }
    report = {
        "kind": "ais.qualification.report",
        "version": 1,
        "assumption": assumption,
        "context": plan.context,
        "candidate_scope": plan.candidate_scope,
        "plan_sha256": digest(committed),
        "pairs_sha256": digest([p.model_dump(mode="json") for p in observed]),
        "result": result,
    }
    return report | {"report_sha256": digest(report)}


def verify_report(report, plan, pairs, *, expected_context, expected_plan_sha256, assumption):
    """Recompute against trusted anchors. An integrity hash is insufficient evidence."""
    recomputed = evaluate(
        plan,
        pairs,
        expected_context=expected_context,
        expected_plan_sha256=expected_plan_sha256,
        assumption=assumption,
    )
    if digest(report) != digest(recomputed):
        raise ValueError("qualification report mismatch")
    return recomputed
