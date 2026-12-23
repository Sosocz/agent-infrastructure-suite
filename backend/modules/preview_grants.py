"""One-time, revocable access to one Preview verdict under a live Flow capability."""

from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime

from backend.core import Tenant
from backend.modules import flow, sync
from backend.modules.certification import digest
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/sync/preview-grants", tags=["Sync"])
KIND = "preview_grant_v1"
RIGHT = "preview.read_state"


class Grant(Input):
    request_id: sync.Name
    tree: Digest
    node: Id
    epoch: flow.Epoch
    beneficiary: sync.Key
    preview_id: Digest
    alternative: Id
    scenario: Id
    expires_at: AwareDatetime


def verdict(ctx, spec):
    body = ctx.get("audit", spec.preview_id)["body"]
    result = body.get("result") or {}
    if result.get("operation") != "preview_v1":
        raise HTTPException(422, "preview_required")
    scenario = result["alternatives"].get(spec.alternative, {}).get(spec.scenario)
    if scenario is None:
        raise HTTPException(422, "unknown_scenario")
    return scenario["state"]


def require_issuer(ctx):
    ctx.allow("manager")
    if "audit" not in ctx.grants:
        raise HTTPException(403, "audit_required")


@router.post("")
def grant(spec: Grant, ctx: Tenant) -> dict[str, Any]:
    """Authorize one named holder to read only the declared scenario state. No execution rights."""
    require_issuer(ctx)
    if spec.beneficiary == ctx.source:
        raise HTTPException(422, "distinct_beneficiary_required")
    gid = digest([KIND, ctx.org, ctx.source, spec.request_id])
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token=KIND + gid)
    payload = spec.model_dump(mode="json")
    old = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id", kind=KIND, id=gid
    ).scalar_one_or_none()
    if old:
        if old["spec"] != payload:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return {"id": gid, "status": old["status"], "can_execute": False}
    flow.holder_exists(ctx, spec.beneficiary)
    node = flow.tree_status(spec.tree, ctx)["flows"].get(spec.node)
    if not node or node["holder"] != spec.beneficiary or node["epoch"] != spec.epoch:
        raise HTTPException(409, "holder_changed")
    if RIGHT not in node["rights"] or node["available"] < 1:
        raise HTTPException(403, "flow_not_eligible")
    verdict(ctx, spec)
    now = flow.now_us(ctx)
    if not now < flow.us(spec.expires_at) <= node["deadline_us"]:
        raise HTTPException(422, "invalid_expiry")
    if node["lease_until"] is not None and node["lease_until"] <= now:
        raise HTTPException(409, "lease_expired")
    # Keep the operation key private until consumption, distinct from the public grant ID.
    body = {"spec": payload, "issuer": ctx.source, "status": "issued", "effect": uuid4().hex}
    ctx.create(KIND, body, id=gid)
    return {"id": gid, "status": "issued", "can_execute": False}


@router.post("/{grant_id}/withdraw")
def revoke(grant_id: Digest, ctx: Tenant) -> dict[str, Any]:
    require_issuer(ctx)
    row = ctx.get(KIND, grant_id, lock=True)
    data = row["body"]
    if data["issuer"] != ctx.source:
        raise HTTPException(404, "not_found")
    if data["status"] == "used":
        raise HTTPException(409, "already_used")
    if data["status"] != "revoked":
        ctx.save(row, data | {"status": "revoked", "revoked_us": flow.now_us(ctx)})
    else:
        ctx.replay = True
    return {"id": grant_id, "status": "revoked", "can_execute": False}


@router.post("/{grant_id}/use")
def use(grant_id: Digest, ctx: Tenant) -> dict[str, Any]:
    """Atomically consume one Flow unit and disclose the verdict. Retries cannot read it again."""
    ctx.allow("agent", "manager")
    row = ctx.get(KIND, grant_id, lock=True)
    data = row["body"]
    spec = Grant.model_validate(data["spec"])
    if ctx.source != spec.beneficiary:
        raise HTTPException(404, "not_found")
    if data["status"] != "issued":
        raise HTTPException(409, "grant_unavailable")
    if not ctx.sql(
        """SELECT 1 FROM api_keys WHERE org=:org AND id=:issuer AND NOT revoked
                      AND role='manager' AND 'sync'=ANY(modules) AND 'audit'=ANY(modules) FOR SHARE""",
        issuer=data["issuer"],
    ).first():
        raise HTTPException(403, "issuer_unavailable")
    # Billing has already restricted the actor to the current plan; the issuer needs Audit too.
    from backend import billing

    if (
        "audit"
        not in billing.plan(
            ctx.sql("SELECT plan FROM organizations WHERE id=:org FOR SHARE").scalar_one()
        )["modules"]
    ):
        raise HTTPException(403, "audit_unavailable")
    previous = ctx.replay
    try:
        receipt = flow.operate(
            spec.tree,
            flow.Effect(
                op="effect",
                flow=spec.node,
                epoch=spec.epoch,
                key=data["effect"],
                right=RIGHT,
                cost=1,
                payload_sha256=digest(data["spec"]),
            ),
            ctx,
        )
        replayed = receipt.get("replayed") or ctx.replay
    finally:
        ctx.replay = previous
    if replayed:
        raise HTTPException(409, "reserved_effect_key")
    # Check after obtaining the Flow lock. A timeout rolls back the ledger entry too.
    state = verdict(ctx, spec)
    at = flow.now_us(ctx)
    if at >= flow.us(spec.expires_at):
        raise HTTPException(409, "grant_expired")
    proof = {
        "id": grant_id,
        "checked_at_us": at,
        "flow_seq": receipt["seq"],
        "tree": spec.tree,
        "node": spec.node,
        "effect": data["effect"],
        "epoch": spec.epoch,
        "actor": ctx.source,
        "issuer": data["issuer"],
        "scope_sha256": digest(data["spec"]),
        "right": RIGHT,
        "units": 1,
    }
    ctx.save(row, data | {"proof": proof, "status": "used"})
    return {"state": state, "proof": proof, "can_execute": False}
