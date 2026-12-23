from fastapi import APIRouter, HTTPException

from backend import missions
from backend.core import Tenant
from backend.responses import Receipt

router = APIRouter(prefix="/coverage", tags=["Agent Coverage"])
router.post("/jobs")(missions.create_job)
router.post("/jobs/{id}/close")(missions.close_job)
router.post("/events")(missions.record)


@router.get("/jobs/{id}")
def coverage_report(id: str, ctx: Tenant) -> Receipt:
    return missions.receipt(ctx, ctx.get("job", id))


@router.get("/jobs/{id}/missing")
def missing(id: str, ctx: Tenant) -> dict[str, list[str]]:
    result = missions.project(ctx, ctx.get("job", id))
    return {"items": sorted(result["coverage"]["missing"])}


@router.get("/jobs/{id}/discrepancies")
def discrepancies(id: str, ctx: Tenant) -> dict[str, list[str]]:
    cov = missions.project(ctx, ctx.get("job", id))["coverage"]
    if "critical_missing" not in cov:
        raise HTTPException(409, "historical_detail_unavailable")
    return {
        name: sorted(cov[name])
        for name in ("overclaimed_items", "critical_missing", "failed_items")
    }
