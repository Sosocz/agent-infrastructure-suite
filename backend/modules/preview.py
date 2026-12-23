"""Persisted previews of declared changes, with Audit authorization and replay."""

from typing import Any

from fastapi import APIRouter, HTTPException

from backend.core import Tenant
from backend.engines.preview import Preview, preview_action
from backend.modules.analysis import advisory, compute
from backend.schemas import Digest, Id

router = APIRouter()


class PreviewRequest(Preview):
    request_id: Id


@router.post("/audit/preview", tags=["Audit"])
def preview(spec: PreviewRequest, ctx: Tenant) -> dict[str, Any]:
    def run(**payload):
        return preview_action(Preview.model_validate(payload)) | {"operation": "preview_v1"}

    return compute(ctx, "audit", spec, run)


@router.get("/audit/preview/{id}", tags=["Audit"])
def preview_result(id: Digest, ctx: Tenant) -> dict[str, Any]:
    body = ctx.get("audit", id)["body"]
    if body.get("result", {}).get("operation") != "preview_v1":
        raise HTTPException(404, "not_found")
    return advisory(body)
