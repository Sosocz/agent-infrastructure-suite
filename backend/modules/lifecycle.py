"""Inspect reported external resources against authoritative tenant-local Sync leases."""

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import Field

from backend.core import Tenant
from backend.engines.lifecycle import Key, LifecycleRequest, ResourceObservation, classify
from backend.modules.sync import member, now, resource_id
from backend.schemas import Input

router = APIRouter()


@router.post("/sync/lifecycle", tags=["Sync"])
def lifecycle(spec: LifecycleRequest, ctx: Tenant) -> dict[str, Any]:
    member(ctx, spec.workspace)
    return inspect(spec, ctx)


def inspect(spec, ctx):
    ids = [resource_id(spec.workspace, o.resource) for o in spec.observations]
    leases = {
        row["resource"]: row
        for row in ctx.sql(
            "SELECT body FROM resources WHERE org=:org AND kind='sync_reservation' AND id=ANY(:ids)",
            ids=ids,
        ).scalars()
    }
    clock = now(ctx)
    return {
        "as_of": clock.isoformat(),
        "basis": "caller_reported_observations_and_current_sync_leases",
        "can_delete": False,
        "resources": {
            o.resource: classify(o, leases.get(o.resource), clock, spec.max_age_seconds)
            for o in spec.observations
        },
    }


class InventorySubmission(Input):
    workspace: Key
    observations: list[ResourceObservation] = Field(min_length=1, max_length=512)


class InventoryInspection(Input):
    workspace: Key
    inventory: Key
    max_age_seconds: Annotated[int, Field(strict=True, ge=1, le=3600)]


@router.post("/sync/lifecycle/inventories", tags=["Sync"])
def submit_inventory(spec: InventorySubmission, ctx: Tenant) -> dict[str, Any]:
    ctx.allow("manager")
    member(ctx, spec.workspace)
    if len({item.resource for item in spec.observations}) != len(spec.observations):
        raise HTTPException(422, "duplicate_resource")
    received = now(ctx)
    if any(item.observed_at > received for item in spec.observations):
        raise HTTPException(422, "future_observation")
    record = spec.model_dump(mode="json") | {
        "publisher": ctx.source,
        "received_at": received.isoformat(),
    }
    return ctx.create("sync_inventory", record)


@router.post("/sync/lifecycle/inspect-inventory", tags=["Sync"])
def inspect_inventory(spec: InventoryInspection, ctx: Tenant) -> dict[str, Any]:
    member(ctx, spec.workspace)
    body = ctx.get("sync_inventory", spec.inventory)["body"]
    if body["workspace"] != spec.workspace:
        raise HTTPException(404, "not_found")
    request = LifecycleRequest(
        workspace=spec.workspace,
        observations=body["observations"],
        max_age_seconds=spec.max_age_seconds,
    )
    return inspect(request, ctx) | {
        "basis": "authenticated_inventory_and_current_sync_leases",
        "inventory": spec.inventory,
        "publisher": body["publisher"],
        "received_at": body["received_at"],
    }
