"""Declared provenance and experimental scheduling with scoped, recoverable results."""

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import ConfigDict, Field

from backend.core import Tenant
from backend.engines import independence
from backend.engines.allocation import Allocation, allocate
from backend.engines.computation import Computation, evaluate
from backend.engines.counterfactual import (
    BinaryIdentification,
    CausalModel,
    evaluate_scm,
    identify_binary,
)
from backend.engines.drift import Drift, assess
from backend.engines.observation import ObservationPlan, plan_observations
from backend.engines.psychometrics import AdaptiveTest, adaptive_test
from backend.engines.pulse_prediction import Prediction, predict
from backend.modules.certification import digest
from backend.schemas import Digest, Id, Input

router = APIRouter()


class Provenance(Input):
    model_config = ConfigDict(str_strip_whitespace=False)
    request_id: Id
    graph: dict[Id, list[Id]] = Field(max_length=4096)
    origins: dict[Id, Id] = Field(max_length=4096)
    evidence: list[Id] = Field(min_length=1, max_length=512)
    failed: list[Id] = Field(default_factory=list, max_length=4096)


Amount = Annotated[int, Field(strict=True, ge=0, le=10**9)]


class Quorum(Input):
    model_config = ConfigDict(str_strip_whitespace=False)
    request_id: Id
    graph: dict[Id, list[Id]] = Field(max_length=4096)
    origins: dict[Id, Id] = Field(max_length=4096)
    evidence: list[Id] = Field(min_length=1, max_length=512)
    quorum: Annotated[int, Field(strict=True, ge=1, le=512)]
    domain_failures: Annotated[int, Field(strict=True, ge=0, le=4096)]
    individual_failures: Annotated[int, Field(strict=True, ge=0, le=512)]


class ObservationRequest(ObservationPlan):
    request_id: Id


class DriftRequest(Drift):
    request_id: Id


class ComputationRequest(Computation):
    request_id: Id


class AllocationRequest(Allocation):
    request_id: Id


class PredictionRequest(Prediction):
    request_id: Id


class AdaptiveTestRequest(AdaptiveTest):
    request_id: Id


class CounterfactualRequest(CausalModel):
    request_id: Id


class CausalBoundsRequest(BinaryIdentification):
    request_id: Id


class Option(Input):
    duration: Annotated[int, Field(strict=True, ge=1, le=10**6)]
    cost: Amount


class TaskOptions(Input):
    model_config = ConfigDict(str_strip_whitespace=False)
    parents: list[Id] = Field(default_factory=list, max_length=128)
    options: dict[Id, Option] = Field(min_length=1, max_length=64)


class Schedule(Input):
    model_config = ConfigDict(str_strip_whitespace=False)
    request_id: Id
    tasks: dict[Id, TaskOptions] = Field(min_length=1, max_length=128)
    deadline: Annotated[int, Field(strict=True, ge=1, le=10**6)]
    budget: Amount


class FixedRisk(Input):
    model_config = ConfigDict(str_strip_whitespace=False)
    request_id: Id
    graph: dict[Id, list[Id]] = Field(min_length=1, max_length=2048)
    sources: list[Id] = Field(min_length=1, max_length=2048)
    effects: list[Id] = Field(min_length=1, max_length=2048)
    risks: dict[Id, Annotated[int, Field(strict=True, ge=0, le=1000000)]] = Field(max_length=2048)


Ppm = Annotated[int, Field(strict=True, ge=0, le=1000000)]


class ReevaluationStratum(Input):
    mass_ppm: Annotated[int, Field(strict=True, ge=1, le=1000000)]
    transported_upper_ppm: Ppm | None = None
    fresh_target_ppm: Ppm
    cost_micros: Amount


class ReevaluationPlan(Input):
    request_id: Id
    strata: dict[Id, ReevaluationStratum] = Field(min_length=1, max_length=128)
    cap_ppm: Ppm


@router.post("/topology/fixed-risk", tags=["Topology"])
def fixed_risk(spec: FixedRisk, ctx: Tenant) -> dict[str, Any]:
    """Bound the probability of an open path for a fixed declared graph. Inputs are marginal upper bounds in ppm."""
    from backend.engines.topology import fixed_risk as estimate

    return compute(ctx, "topology", spec, estimate)


def solve(**spec):
    from backend.engines.topology import solve as optimize

    return optimize(**spec, seconds=1.0)


def admit_solver(ctx, product):
    """Bound active solves across workers sharing this database. Never queue for a slot."""

    def take(name):
        return ctx.sql(
            "SELECT pg_try_advisory_xact_lock(hashtextextended(:name, 0))",
            name=f"ais:{product}:v1:" + name,
        ).scalar_one()

    if not take("org:" + ctx.org):
        raise HTTPException(429, f"{product}_org_busy")
    if not any(take("slot:" + str(slot)) for slot in range(2)):
        raise HTTPException(429, f"{product}_busy")


def advisory(body):
    """An analysis informs a decision and never authorizes one, including results stored earlier."""
    return body | {"can_execute": False}


def compute(ctx, product, spec, fn, *, namespace=None):
    ctx.allow("manager")
    scope = ["ais.analysis.v1", product, ctx.org, ctx.source, spec.request_id]
    if namespace is not None:
        scope.append(namespace)
    ident = digest(scope)
    payload = spec.model_dump(exclude={"request_id"})
    fingerprint = digest(payload)
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token="analysis:" + ident)
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
        kind=product,
        id=ident,
    ).scalar_one_or_none()
    if previous:
        if previous["input_sha256"] != fingerprint:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return advisory(previous)
    if product in ("topology", "audit"):
        admit_solver(ctx, product)
    try:
        result = fn(**payload)
    except ImportError as exc:
        raise HTTPException(503, "solver_unavailable") from exc
    except ValueError as exc:
        raise HTTPException(422, "invalid_model") from exc
    body = {"id": ident, "input_sha256": fingerprint, "capability": product, "result": result}
    ctx.create(product, body, id=ident)
    return advisory(body)


@router.post("/independence/analyze", tags=["Independence"])
def analyze(spec: Provenance, ctx: Tenant) -> dict[str, Any]:
    """Bound disjoint sets of known recorded origins. This establishes no statistical independence."""
    return compute(ctx, "independence", spec, independence.analyze)


@router.get("/independence/{id}", tags=["Independence"])
def provenance_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return advisory(ctx.get("independence", id)["body"])


@router.post("/independence/quorum", tags=["Independence"])
def qualify_quorum(spec: Quorum, ctx: Tenant) -> dict[str, Any]:
    """Qualify a fixed quorum under declared common-cause failures and exact witnesses."""
    from backend.engines.quorum import qualify

    return compute(ctx, "independence", spec, qualify)


@router.post("/topology/solve", tags=["Topology"])
def schedule(spec: Schedule, ctx: Tenant) -> dict[str, Any]:
    """Experimental. Optimize the declared model only. Durations and costs are caller estimates."""
    return compute(ctx, "topology", spec, solve)


@router.get("/topology/{id}", tags=["Topology"])
def schedule_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return advisory(ctx.get("topology", id)["body"])


@router.post("/audit/reevaluation-plan", tags=["Audit"])
def reevaluation(spec: ReevaluationPlan, ctx: Tenant) -> dict[str, Any]:
    """Optimize conditional inspection targets and declared cost. Never certify a claim."""
    from backend.engines.audit import reevaluation_plan

    return compute(ctx, "audit", spec, reevaluation_plan)


@router.post("/audit/observation-plan", tags=["Audit"])
def observation_plan(spec: ObservationRequest, ctx: Tenant) -> dict[str, Any]:
    """Experimental finite joint-law decision analysis with path-wise observation budgets."""
    return compute(
        ctx,
        "audit",
        spec,
        lambda **payload: plan_observations(ObservationPlan.model_validate(payload)),
    )


@router.get("/audit/observation-plan/{id}", tags=["Audit"])
def observation_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return model_result(ctx, id, "finite_joint_decision_v1")


@router.post("/audit/drift", tags=["Audit"])
def drift(spec: DriftRequest, ctx: Tenant) -> dict[str, Any]:
    """Replay a fixed sequential test under explicit precommitment and conditional-mean assumptions."""
    return compute(ctx, "audit", spec, lambda **payload: assess(Drift.model_validate(payload)))


@router.get("/audit/drift/{id}", tags=["Audit"])
def drift_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return model_result(ctx, id, "fixed_conditional_floor_betting_v1")


def model_result(ctx, id, model):
    body = ctx.get("audit", id)["body"]
    if body.get("result", {}).get("model") != model:
        raise HTTPException(404, "not_found")
    return advisory(body)


@router.post("/audit/computation", tags=["Audit"])
def computation(spec: ComputationRequest, ctx: Tenant) -> dict[str, Any]:
    """Evaluate a declared integer DAG and retain a reproducible output-specific packet."""
    return compute(
        ctx, "audit", spec, lambda **payload: evaluate(Computation.model_validate(payload))
    )


@router.get("/audit/computation/{id}", tags=["Audit"])
def computation_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return model_result(ctx, id, "ais_integer_dag_v1")


@router.post("/audit/compact-computation", tags=["Audit"])
def compact_computation(spec: ComputationRequest, ctx: Tenant) -> dict[str, Any]:
    """Deduplicate an integer DAG packet and retain explicit output aliases."""
    return compute(
        ctx,
        "audit",
        spec,
        lambda **payload: evaluate(Computation.model_validate(payload), compact=True),
        namespace="compact-computation",
    )


@router.get("/audit/compact-computation/{id}", tags=["Audit"])
def compact_computation_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return model_result(ctx, id, "ais_integer_dag_compact_v1")


@router.post("/audit/allocation", tags=["Audit"])
def allocation(spec: AllocationRequest, ctx: Tenant) -> dict[str, Any]:
    """Propose integer stratified sample counts under a declared observation budget."""
    return compute(
        ctx, "audit", spec, lambda **payload: allocate(Allocation.model_validate(payload))
    )


@router.get("/audit/allocation/{id}", tags=["Audit"])
def allocation_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return model_result(ctx, id, "stratified_variance_allocation_v1")


@router.post("/audit/prediction", tags=["Audit"])
def prediction(spec: PredictionRequest, ctx: Tenant) -> dict[str, Any]:
    """Replay prequential failure forecasts over a declared passive history."""
    return compute(
        ctx, "audit", spec, lambda **payload: predict(Prediction.model_validate(payload))
    )


@router.get("/audit/prediction/{id}", tags=["Audit"])
def prediction_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return model_result(ctx, id, "pulse_kt_mixture_v1")


@router.post("/audit/adaptive-test", tags=["Audit"])
def plan_adaptive_test(spec: AdaptiveTestRequest, ctx: Tenant) -> dict[str, Any]:
    """Plan an adaptive item sequence from a declared finite psychometric model."""
    return compute(
        ctx, "audit", spec, lambda **payload: adaptive_test(AdaptiveTest.model_validate(payload))
    )


@router.get("/audit/adaptive-test/{id}", tags=["Audit"])
def adaptive_test_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return model_result(ctx, id, "finite_irt_adaptive_v1")


@router.post("/audit/counterfactual", tags=["Audit"])
def counterfactual(spec: CounterfactualRequest, ctx: Tenant) -> dict[str, Any]:
    """Evaluate observational, interventional and counterfactual queries in a declared SCM."""
    return compute(
        ctx, "audit", spec, lambda **payload: evaluate_scm(CausalModel.model_validate(payload))
    )


@router.get("/audit/counterfactual/{id}", tags=["Audit"])
def counterfactual_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return model_result(ctx, id, "finite_scm_v1")


@router.post("/audit/causal-bounds", tags=["Audit"])
def causal_bounds(spec: CausalBoundsRequest, ctx: Tenant) -> dict[str, Any]:
    """Compute sharp binary potential-outcome bounds under declared assumptions."""
    return compute(
        ctx,
        "audit",
        spec,
        lambda **payload: identify_binary(BinaryIdentification.model_validate(payload)),
    )


@router.get("/audit/causal-bounds/{id}", tags=["Audit"])
def causal_bounds_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return model_result(ctx, id, "binary_causal_bounds_v1")


@router.get("/audit/reevaluation-plan/{id}", tags=["Audit"])
def reevaluation_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    return advisory(ctx.get("audit", id)["body"])
