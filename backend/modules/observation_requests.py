"""Persist measurement requirements as existing Sync tasks, without dispatching tools."""

import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, Field

from backend.core import Tenant
from backend.modules import sync
from backend.modules.certification import digest
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/sync/observations", tags=["Sync"])
KIND = "observation_request_v1"


class ObservationRequest(Input):
    request_id: sync.Name
    workspace: sync.Key
    measurement: Id
    unit: Id
    max_age_seconds: Annotated[int, Field(strict=True, ge=1, le=10**12)]
    deadline: AwareDatetime
    plan_id: Digest | None = None
    # Absent: readings must be equal as text. Present: both readings are decimal numbers and agree when
    # |collected - reviewed| <= tolerance. The tolerance is part of the hashed contract.
    tolerance: Annotated[str, Field(pattern=r"^\d{1,15}(\.\d{1,15})?$")] | None = None


@router.post("")
def request_observation(spec: ObservationRequest, ctx: Tenant) -> dict[str, Any]:
    ctx.allow("manager")
    sync.member(ctx, spec.workspace)
    ident = digest([KIND, ctx.org, ctx.source, spec.request_id])
    if spec.plan_id is not None and "audit" not in ctx.grants:
        raise HTTPException(403, "audit_required")
    payload = spec.model_dump(mode="json", exclude_none=True)
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token=KIND + ident)
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
        kind=KIND,
        id=ident,
    ).scalar_one_or_none()
    if previous:
        if previous["request"] != payload:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return previous["receipt"]
    if spec.deadline <= sync.now(ctx):
        raise HTTPException(422, "deadline_passed")
    contract = {key: value for key, value in payload.items() if key != "request_id"}
    if spec.plan_id is not None:
        plan = ctx.get("audit", spec.plan_id)["body"]
        result = plan.get("result") or {}
        match result.get("model"):
            case "finite_joint_decision_v1":
                root = result.get("tree") or {}
                measurement = root.get("name") if root.get("type") == "observe" else None
            case "finite_irt_adaptive_v1":
                measurement = (result.get("policy") or {}).get("item")
            case _:
                raise HTTPException(404, "not_found")
        if result["status"] != "optimal" or measurement is None:
            raise HTTPException(409, "plan_has_no_initial_observation")
        if measurement != spec.measurement:
            raise HTTPException(409, "plan_measurement_mismatch")
        contract["plan_input_sha256"] = plan["input_sha256"]
    contract_sha256 = digest([KIND, contract])
    sync.mutate(
        sync.Add(
            op="add_task",
            request_id=ident,
            workspace=spec.workspace,
            task=ident,
            input_sha256=contract_sha256,
        ),
        ctx,
    )
    receipt = {
        "id": ident,
        "workspace": spec.workspace,
        "task": ident,
        "contract_sha256": contract_sha256,
        "can_execute": False,
    }
    ctx.create(KIND, {"request": payload, "contract": contract, "receipt": receipt}, id=ident)
    return receipt


class MeasurementReading(Input):
    revision: sync.Number
    epoch: sync.Number
    value: Annotated[str, Field(min_length=1, max_length=256, pattern=r"^[^\x00]+$")]
    observed_at: AwareDatetime
    evidence_sha256: Digest


NUMBER = re.compile(r"-?\d{1,30}(\.\d{1,30})?")


def agree(collected, reviewed, tolerance):
    """Exact text equality, or decimal distance within the contracted tolerance (no float rounding)."""
    if tolerance is None:
        return collected == reviewed
    return abs(Decimal(collected) - Decimal(reviewed)) <= Decimal(tolerance)


def _reading(id, reading, ctx, *, review):
    ctx.allow("reviewer" if review else "agent")
    row = ctx.get(KIND, id, lock=True)
    data = row["body"]
    workspace = data["contract"]["workspace"]
    sync.member(ctx, workspace, lock=True)
    task = sync.task_row(ctx, workspace, id, lock=True)["body"]
    if (task["revision"], task["epoch"]) != (reading.revision, reading.epoch):
        raise HTTPException(409, "stale_version")
    if task["input_sha256"] != data["receipt"]["contract_sha256"]:
        raise HTTPException(409, "contract_changed")
    stage = "validation" if review else "collection"
    record = reading.model_dump(mode="json") | {"actor": ctx.source}
    old = data.get(stage)
    if old and old["revision"] == reading.revision and old["epoch"] == reading.epoch:
        if old != record:
            raise HTTPException(409, "reading_conflict")
        ctx.replay = True
        return old
    now = sync.now(ctx)
    contract = data["contract"]
    if now >= datetime.fromisoformat(contract["deadline"]):
        raise HTTPException(409, "deadline_passed")

    def fresh(timestamp):
        return 0 <= (now - timestamp).total_seconds() <= contract["max_age_seconds"]

    if not fresh(reading.observed_at):
        raise HTTPException(422, "reading_outside_window")
    tolerance = contract.get("tolerance")
    if tolerance is not None and not NUMBER.fullmatch(reading.value):
        raise HTTPException(422, "numeric_reading_required")
    fence = {
        "workspace": workspace,
        "task": id,
        "revision": reading.revision,
        "epoch": reading.epoch,
    }
    if review:
        collected = data.get("collection")
        if (
            not collected
            or collected["revision"] != reading.revision
            or collected["epoch"] != reading.epoch
        ):
            raise HTTPException(409, "collection_required")
        if not fresh(datetime.fromisoformat(collected["observed_at"])):
            raise HTTPException(409, "collection_expired")
        if not agree(collected["value"], reading.value, tolerance):
            raise HTTPException(409, "measurement_mismatch")
        result = digest([id, task["input_sha256"], collected])
        sync.mutate(
            sync.Review(
                **fence,
                request_id=uuid4().hex,
                op="review",
                result_sha256=result,
                verdict="approve",
            ),
            ctx,
        )
    else:
        result = digest([id, task["input_sha256"], record])
        sync.mutate(
            sync.Submit(**fence, request_id=uuid4().hex, op="submit_result", result_sha256=result),
            ctx,
        )
        sync.mutate(sync.RequestReview(**fence, request_id=uuid4().hex, op="request_review"), ctx)
        data.pop("validation", None)
    data[stage] = record
    ctx.save(row, data)
    return record


@router.post("/{id}/collect")
def collect_observation(id: Digest, reading: MeasurementReading, ctx: Tenant) -> dict[str, Any]:
    """Record the lease owner's timestamped reading and request independent review."""
    return _reading(id, reading, ctx, review=False)


@router.post("/{id}/validate")
def validate_observation(id: Digest, reading: MeasurementReading, ctx: Tenant) -> dict[str, Any]:
    """Compare a reviewer's timestamped reading to the collected one: exact text, or within the tolerance."""
    return _reading(id, reading, ctx, review=True)


@router.get("/{id}")
def observation_status(id: Digest, ctx: Tenant) -> dict[str, Any]:
    data = ctx.get(KIND, id)["body"]
    contract, receipt = data["contract"], data["receipt"]
    sync.member(ctx, contract["workspace"])
    task = sync.task_row(ctx, contract["workspace"], receipt["task"])["body"]
    deadline = ObservationRequest.model_validate(data["request"]).deadline
    return {
        **receipt,
        "contract": contract,
        "task_state": task["state"],
        "owner": task["owner"],
        "epoch": task["epoch"],
        "revision": task["revision"],
        "result_sha256": task.get("result_sha256"),
        "contract_current": task["input_sha256"] == receipt["contract_sha256"],
        "deadline_passed": sync.now(ctx) >= deadline,
        "collection": data.get("collection"),
        "validation": data.get("validation"),
        "observation_verified": bool(
            data.get("validation")
            and task["state"] == "reviewed"
            and task["reviewer"] == data["validation"]["actor"]
            and task["revision"] == data["validation"]["revision"]
            and task["epoch"] == data["validation"]["epoch"]
        ),
    }
