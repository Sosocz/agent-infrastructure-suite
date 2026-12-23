from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, StrictBool, model_validator

from backend import audit_family, history, missions, sampling
from backend.core import Tenant
from backend.responses import Created, Report
from backend.schemas import Id, Input, Job, Money

router = APIRouter(prefix="/contracts", tags=["Agent Contract"])


class Certification(Input):
    """How coverage is certified. Fixed with the contract, before the mission starts."""

    mode: Literal["exhaustive", "statistical"] = "exhaustive"
    campaign: audit_family.Campaign | None = None
    risk_limit: (
        Annotated[
            Decimal,
            Field(
                gt=0,
                le=Decimal("0.2"),
                decimal_places=9,
                description="Maximum probability of certifying a false coverage claim.",
            ),
        ]
        | None
    ) = None
    prior: list[Annotated[int, Field(strict=True, ge=1, le=10**6)]] = Field(
        default_factory=lambda: [1, 1],
        min_length=2,
        max_length=2,
        description="Beta prior on the defect count. Changes the number of checks, never validity.",
    )

    @model_validator(mode="after")
    def check_policy(self):
        if (self.mode == "statistical") != (self.risk_limit is not None):
            raise ValueError("risk_limit is required in statistical mode and only there")
        if self.mode == "exhaustive" and (self.prior != [1, 1] or self.campaign is not None):
            raise ValueError("prior and campaign apply to statistical mode only")
        return self


class ContractRules(Input):
    minimum_coverage: Annotated[Decimal, Field(gt=0, le=1, decimal_places=9)] = Decimal(1)
    maximum_cost_micros: Money | None = None
    output_format: Id | None = None
    deadline_seconds: (
        Annotated[
            int,
            Field(
                strict=True,
                gt=0,
                le=31536000,
                description="Seconds from job creation on the server. Equality meets the deadline.",
            ),
        ]
        | None
    ) = None
    human_review: StrictBool = False
    certification: Certification | None = None


class Contract(ContractRules):
    job_id: Id


class ContractMission(Input):
    job: Job
    contract: ContractRules


@router.post("/missions")
def create_mission(spec: ContractMission, ctx: Tenant) -> Created:
    """Create a job with its immutable contract in a single transaction."""
    job = missions.create_job(spec.job, ctx)
    return create_contract(Contract(job_id=job["id"], **spec.contract.model_dump()), ctx)


@router.post("")
def create_contract(spec: Contract, ctx: Tenant) -> Created:
    job = ctx.get("job", spec.job_id, lock=True)
    body = job["body"]
    if (
        "contract" in body
        or "closed_at" in body
        or ctx.sql(
            "SELECT 1 FROM events WHERE org=:org AND job=:id LIMIT 1", id=spec.job_id
        ).first()
    ):
        raise HTTPException(409, "mission_started")
    rules = spec.model_dump(mode="json")
    # Exhaustive is the default: its contracts keep the historical form and digest.
    if spec.certification is None or spec.certification.mode == "exhaustive":
        rules.pop("certification")
    else:
        if body.get("policy", 1) != 3:
            raise HTTPException(409, "historical_policy")
        # Pydantic permits redundant trailing zeroes. The v2 wire format is stricter.
        rules["minimum_coverage"] = format(spec.minimum_coverage.normalize(), "f")
        rules["certification"]["risk_limit"] = format(
            spec.certification.risk_limit.normalize(), "f"
        )
        problem = sampling.validate(body["items"], body["critical"], spec.minimum_coverage)
        if problem:
            raise HTTPException(422, problem)
        policy = rules["certification"]
        policy.pop("campaign")
        if spec.certification.campaign:
            audit_family.bind(ctx, body, policy, spec.certification.campaign)
    body["contract"] = rules
    ctx.save(job, body)
    return {"id": spec.job_id}


def statistical_job(ctx, id, *, lock=False):
    job = ctx.get("job", id, lock=lock)
    if "certification" not in job["body"].get("contract", {}):
        raise HTTPException(409, "not_statistical_contract")
    return job


@router.post("/{id}/audit/start")
def start_audit(id: str, ctx: Tenant) -> dict[str, Any]:
    """Freeze the mission and draw the audit order. Agent events are refused from now on."""
    ctx.allow("manager")
    job = statistical_job(ctx, id, lock=True)
    body = job["body"]
    history.require_open(body)
    if "audit" in body:
        raise HTTPException(409, "audit_started")
    audit_family.charge(ctx, job)
    body["audit"] = sampling.start(body) | {
        "started_at": ctx.sql("SELECT clock_timestamp()").scalar_one().isoformat()
    }
    ctx.save(job, body)
    return audit_status(id, ctx)


@router.get("/{id}/audit")
def audit_status(
    id: str,
    ctx: Tenant,
    next: Annotated[int, Query(ge=0, le=1000)] = 20,
    unit_cost_micros: Annotated[int | None, Query(ge=0, le=10**12)] = None,
) -> dict[str, Any]:
    """Audit state, the next items to check in the committed order, and the check plan."""
    job = statistical_job(ctx, id)
    body = job["body"]
    cov = missions.project(ctx, job)["coverage"]
    result = {"job_id": id, **sampling.state(body, cov), **audit_family.status(ctx, body)}
    if "audit" in body:
        sequence, flags = sampling.outcomes(body, cov)
        result["seed"] = body["audit"]["seed"]
        result["started_at"] = body["audit"]["started_at"]
        result["next_items"] = sequence[len(flags) : len(flags) + next]
    if unit_cost_micros is not None:
        result["plan"] = sampling.plan(body, unit_cost_micros)
    return result


@router.post("/{id}/validate")
@router.get("/{id}/report")
def report(id: str, ctx: Tenant) -> Report:
    job = ctx.get("job", id)
    if "contract" not in job["body"]:
        raise HTTPException(404, "contract_not_found")
    return missions.check_contract(ctx, job, missions.project(ctx, job))


@router.get("/{id}/violations")
def violations(id: str, ctx: Tenant) -> dict[str, list[str]]:
    return {"violations": report(id, ctx)["violations"]}
