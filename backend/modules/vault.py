from fractions import Fraction
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, StrictFloat, StrictInt, model_validator

from backend.core import Tenant
from backend.engines import experiments
from backend.responses import Created, Page
from backend.schemas import Digest, Id, Input, Money

router = APIRouter(prefix="/experiments", tags=["Experiment Vault"])


@router.get("")
def list_experiments(
    ctx: Tenant,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> Page:
    """Experiments, newest first."""
    return ctx.page("experiment", limit, offset)


DecimalText = Annotated[str, Field(max_length=128, pattern=experiments.DECIMAL)]
Metric = StrictInt | StrictFloat | DecimalText


class Experiment(Input):
    mode: Literal["deterministic", "stochastic"] = "deterministic"
    hypothesis: Annotated[str, Field(min_length=1, max_length=512)]
    code_sha256: Digest
    image_sha256: Digest
    dataset_sha256: Digest
    model: Id
    seed: StrictInt
    abs_tol: Metric = 0
    rel_tol: Metric = 0

    @model_validator(mode="after")
    def tolerances(self):
        if (
            not experiments.number(self.abs_tol)
            or not experiments.number(self.rel_tol)
            or Fraction(self.abs_tol) < 0
            or not 0 <= Fraction(self.rel_tol) < 1
        ):
            raise ValueError("invalid_tolerance")
        return self

    dependencies: dict[Id, Id] = Field(default_factory=dict, max_length=1000)
    parameters: dict[Id, Id | StrictInt | StrictFloat] = Field(
        default_factory=dict, max_length=1000
    )


class Artifact(Input):
    name: Id
    sha256: Digest


class Metrics(Input):
    inputs_sha256: Digest | None = None
    series: Literal["reference", "observed"]
    values: list[Metric] = Field(min_length=1, max_length=100000)
    spend_micros: Money | None = None
    failures: list[Id] = Field(default_factory=list, max_length=1000)


@router.post("")
def create(spec: Experiment, ctx: Tenant) -> Created:
    return ctx.create("experiment", spec.model_dump() | {"artifacts": {}, "metrics": {}})


@router.post("/{id}/artifacts")
def artifact(id: str, spec: Artifact, ctx: Tenant) -> Created:
    row = ctx.get("experiment", id, lock=True)
    artifacts = row["body"]["artifacts"]
    if spec.name in artifacts:
        raise HTTPException(409, "artifact_exists")
    artifacts[spec.name] = spec.sha256
    ctx.save(row, row["body"])
    return {"id": id}


def comparison(body):
    metrics = body["metrics"]
    if len(metrics) < 2:
        return {"status": "insufficient_data"}
    fingerprints = [metrics[k].get("inputs_sha256") for k in ("reference", "observed")]
    if fingerprints[0] != fingerprints[1]:
        return {
            "status": "not_reproducible",
            "reason": "input_changed",
            "relation": "not_comparable",
        }
    try:
        result = experiments.compare(
            metrics["reference"]["values"],
            metrics["observed"]["values"],
            abs_tol=body["abs_tol"],
            rel_tol=body["rel_tol"],
        )
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, "invalid_or_unaligned_metrics") from exc
    if body.get("mode") == "stochastic":
        return {key: result[key] for key in ("mean_delta", "sample_sd", "pairs")} | {
            "status": "descriptive"
        }
    status = "within_tolerance" if result["within_tolerance"] else "mismatch"
    if result["within_tolerance"] and fingerprints[0] and result["relation"] == "exact":
        status = "reproduced"
    return result | {"status": status, "inputs": "declared" if fingerprints[0] else "unknown"}


@router.post("/{id}/metrics")
def metrics(id: str, spec: Metrics, ctx: Tenant) -> Created:
    row = ctx.get("experiment", id, lock=True)
    values = row["body"]["metrics"]
    if spec.series in values:
        raise HTTPException(409, "series_exists")
    if any(not experiments.number(x) for x in spec.values):
        raise HTTPException(422, "invalid_metric")
    values[spec.series] = spec.model_dump()
    comparison(row["body"])
    ctx.save(row, row["body"])
    return {"id": id}


@router.get("/{id}/manifest")
def manifest(id: str, ctx: Tenant) -> dict[str, Any]:
    return ctx.get("experiment", id)["body"]


@router.get("/{id}/compare")
def compare(id: str, ctx: Tenant) -> dict[str, Any]:
    return comparison(ctx.get("experiment", id)["body"])
