"""Durable autonomy ladder: permits, human approval, random audits and automatic demotion.

The orchestrator asks for a permit before each action. The database draws the audit, checks the
current level and records the decision. An independent observer closes audited permits. Level
changes apply to permits already issued but not redeemed, so a demotion is a revocation. AIS
decides and records: the executor must redeem the permit at the point of effect.
"""

import secrets
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, StrictBool, model_validator

from backend.core import Tenant
from backend.engines import autonomy as engine
from backend.modules.assurance import Key
from backend.modules.certification import digest
from backend.modules.pulse import time_us
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/audit/autonomy", tags=["Audit"])
KIND = "autonomy_v1"
PERMIT = "autonomy_permit_v1"
MAX_OPEN = 1024
MAX_JOURNAL = 256


class Policy(engine.Ladder):
    request_id: Id
    agent: Key
    observer: Key
    capability: Id
    model_revision: Id

    @model_validator(mode="after")
    def separated(self):
        if self.agent == self.observer:
            raise ValueError("observer_must_differ_from_agent")
        return self


class PermitRequest(Input):
    request_id: Id
    action_sha256: Digest
    loss: Annotated[int, Field(strict=True, ge=0, le=10**12)]
    reversible: StrictBool
    valid_seconds: Annotated[int, Field(strict=True, ge=1, le=86400)] = 300
    # After redemption, the time left to the observer before silence counts as a failure.
    outcome_seconds: Annotated[int, Field(strict=True, ge=1, le=31 * 86400)] = 86400


class Outcome(Input):
    permit: Digest
    outcome: Literal["success", "failure", "critical"]
    evidence_sha256: Digest


class Reset(Input):
    model_revision: Id
    reason: Id


class Redemption(Input):
    action_sha256: Digest


def load(ctx, ident, lock=True):
    row = ctx.get(KIND, ident, lock=lock)
    body = row["body"]
    return (
        row,
        body,
        engine.Ladder.model_validate({k: body["policy"][k] for k in engine.Ladder.model_fields}),
    )


def journal(body, changes, at):
    for change in changes:
        body["changes"] += 1
        body["journal"].append(change | {"seq": body["changes"], "at_us": at})
    body["journal"] = body["journal"][-MAX_JOURNAL:]


def current(body, permit):
    """Whether the permit was issued since the last reset: only then does it say something."""
    return permit.get("generation", 0) == body.get("generation", 0)


def settle(ctx, body, ladder, at):
    """Silence past the outcome deadline is a failure. Stale evidence ends autonomy."""
    # `open` holds permits not redeemed yet, `due` the audited actions waiting for their outcome.
    due = body.setdefault("due", {})
    for permit_id, deadline in sorted({**body["open"], **due}.items(), key=lambda kv: kv[::-1]):
        if deadline > at:
            break
        body["open"].pop(permit_id, None)
        due.pop(permit_id, None)
        row = ctx.get(PERMIT, permit_id, lock=True)
        permit = row["body"]
        if permit["state"] == "redeemed":
            ctx.save(row, permit | {"state": "closed", "outcome": "unresolved", "closed_us": at})
            if current(body, permit):
                changes = engine.observe(
                    ladder, body["state"], "failure", at, pending=len(due), renews=False
                )
                journal(body, changes, at)
        else:
            ctx.save(row, permit | {"state": "expired"})
    lapsed = engine.expire(ladder, body["state"], at)
    if lapsed:
        journal(body, [lapsed], at)


def view(ctx, ident, body, ladder):
    report = {
        "id": ident,
        "agent": body["policy"]["agent"],
        "capability": body["policy"]["capability"],
        "model_revision": body["model_revision"],
        **engine.outlook(ladder, body["state"]),
        "total_units": body["state"]["total_units"],
        "total_failures": body["state"]["total_failures"],
        "open_permits": len(body["open"]) + len(body.get("due", {})),
        "assumptions": engine.ASSUMPTIONS,
        "can_execute": False,
    }
    if ctx.source == body["policy"]["agent"]:
        # The count drops on redemption only when the action is not audited.
        del report["open_permits"]
    return report


@router.post("")
def create(spec: Policy, ctx: Tenant) -> dict[str, Any]:
    """Freeze a ladder for one agent key, capability and model revision. Starts supervised."""
    ctx.allow("manager")
    ident = digest([KIND, ctx.org, ctx.source, spec.request_id])
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:t,0))", t=KIND + ident)
    old = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id", kind=KIND, id=ident
    ).scalar_one_or_none()
    policy = spec.model_dump()
    if old:
        if old["policy"] != policy:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return old["receipt"]
    valid = {
        r.id: r.role
        for r in ctx.sql(
            "SELECT id,role FROM api_keys WHERE org=:org AND id=ANY(:ids) AND NOT revoked",
            ids=[spec.agent, spec.observer],
        )
    }
    if spec.agent not in valid or valid.get(spec.observer) != "observer":
        raise HTTPException(422, "invalid_agent_or_observer")
    receipt = {
        "id": ident,
        "policy_sha256": digest(policy),
        "level": 0,
        "level_name": "supervised",
        "assumptions": engine.ASSUMPTIONS,
        "can_execute": False,
    }
    ctx.create(
        KIND,
        {
            "policy": policy,
            "receipt": receipt,
            "model_revision": spec.model_revision,
            "state": engine.start(spec),
            "open": {},
            "due": {},
            "generation": 0,
            "changes": 0,
            "journal": [],
        },
        id=ident,
    )
    return receipt


@router.get("/{id}")
def status(id: Digest, ctx: Tenant) -> dict[str, Any]:
    """Current level after applying lapsed deadlines and stale evidence."""
    ctx.allow("manager")
    row, body, ladder = load(ctx, id)
    before = body["changes"], len(body["open"]) + len(body.get("due", {}))
    settle(ctx, body, ladder, time_us(ctx))
    if before != (body["changes"], len(body["open"]) + len(body["due"])):
        ctx.save(row, body)
    return view(ctx, id, body, ladder) | {"journal": body["journal"]}


def public(ctx, body, permit):
    """The audit draw is removed for the agent's own key: it must not influence the action."""
    hidden = {"request", "audited"} if ctx.source == body["policy"]["agent"] else {"request"}
    return {k: v for k, v in permit.items() if k not in hidden} | {"can_execute": False}


@router.post("/{id}/permits")
def request_permit(id: Digest, spec: PermitRequest, ctx: Tenant) -> dict[str, Any]:
    """Decide one action. `audited` is for the orchestrator only: never show it to the agent."""
    ctx.allow("manager")
    row, body, ladder = load(ctx, id)
    if ctx.source == body["policy"]["agent"]:
        raise HTTPException(403, "agent_cannot_issue_its_own_permit")
    permit_id = digest([PERMIT, ctx.org, ctx.source, id, spec.request_id])
    old = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
        kind=PERMIT,
        id=permit_id,
    ).scalar_one_or_none()
    if old:
        if old["request"] != spec.model_dump():
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return public(ctx, body, old)
    at = time_us(ctx)
    settle(ctx, body, ladder, at)
    if len(body["open"]) + len(body["due"]) >= MAX_OPEN:
        raise HTTPException(409, "too_many_open_permits")
    decision = engine.decide(ladder, body["state"], spec.loss, spec.reversible)
    level = body["state"]["level"]
    autonomous = decision["mode"] == "autonomous"
    audited = not autonomous or secrets.randbelow(engine.PPM) < ladder.levels[level - 1].audit_ppm
    permit = {
        "id": permit_id,
        "autonomy": id,
        "action_sha256": spec.action_sha256,
        **decision,
        "level": level,
        "generation": body.get("generation", 0),
        "audited": audited,
        "state": "authorized" if autonomous else "awaiting_approval",
        "requested_by": ctx.source,
        "approved_by": None,
        "expires_us": at + spec.valid_seconds * 1_000_000,
        "request": spec.model_dump(),
    }
    ctx.create(PERMIT, permit, id=permit_id)
    body["open"][permit_id] = permit["expires_us"]
    ctx.save(row, body)
    return public(ctx, body, permit)


def open_permit(ctx, ident, permit_id):
    row = ctx.get(PERMIT, permit_id, lock=True)
    if row["body"]["autonomy"] != ident:
        raise HTTPException(404, "not_found")
    return row, dict(row["body"])


@router.post("/{id}/permits/{permit}/approve")
def approve(id: Digest, permit: Digest, ctx: Tenant) -> dict[str, Any]:
    """Second-person approval of a supervised action, by a key other than the requester's."""
    ctx.allow("manager")
    _, body, _ = load(ctx, id)
    row, data = open_permit(ctx, id, permit)
    if ctx.source in (data["requested_by"], body["policy"]["agent"]):
        raise HTTPException(403, "distinct_approver_required")
    if data["state"] == "authorized" and data["approved_by"] == ctx.source:
        ctx.replay = True
        return public(ctx, body, data)
    if data["state"] != "awaiting_approval" or time_us(ctx) >= data["expires_us"]:
        raise HTTPException(409, "permit_not_awaiting_approval")
    data |= {"state": "authorized", "approved_by": ctx.source}
    ctx.save(row, data)
    return public(ctx, body, data)


@router.post("/{id}/permits/{permit}/redeem")
def redeem(id: Digest, permit: Digest, spec: Redemption, ctx: Tenant) -> dict[str, Any]:
    """Consume a permit once, at the point of effect. A demotion since issuance refuses it."""
    ctx.allow("manager")
    row, body, ladder = load(ctx, id)
    at = time_us(ctx)
    settle(ctx, body, ladder, at)
    permit_row, data = open_permit(ctx, id, permit)
    if data["action_sha256"] != spec.action_sha256:
        raise HTTPException(409, "action_mismatch")
    if data["state"] != "authorized" or at >= data["expires_us"]:
        raise HTTPException(409, "permit_unavailable")
    if not current(body, data):
        raise HTTPException(409, "issued_before_the_last_reset")
    if data["mode"] == "autonomous" and body["state"]["level"] < data["required_level"]:
        raise HTTPException(409, "autonomy_reduced")
    data |= {"state": "redeemed", "redeemed_us": at}
    ctx.save(permit_row, data)
    body["open"].pop(permit, None)
    if data["audited"]:
        body["due"][permit] = at + data["request"]["outcome_seconds"] * 1_000_000
    ctx.save(row, body)
    return public(ctx, body, data)


@router.post("/{id}/observe")
def observe(id: Digest, spec: Outcome, ctx: Tenant) -> dict[str, Any]:
    """Close a permit with its observed outcome, by the policy's observer key.

    Outcomes of unaudited actions are accepted only when bad: counting volunteered successes
    would let selective reporting buy autonomy.
    """
    ctx.allow("observer")
    row, body, ladder = load(ctx, id)
    if ctx.source != body["policy"]["observer"]:
        raise HTTPException(403, "observer_not_assigned")
    at = time_us(ctx)
    settle(ctx, body, ladder, at)
    permit_row, data = open_permit(ctx, id, spec.permit)
    if data["state"] == "closed":
        if (data.get("outcome"), data.get("evidence_sha256")) != (
            spec.outcome,
            spec.evidence_sha256,
        ):
            raise HTTPException(409, "outcome_conflict")
        ctx.replay = True
        return data["receipt"]
    if data["state"] != "redeemed":
        raise HTTPException(409, "permit_not_redeemed")
    if not data["audited"] and spec.outcome == "success":
        raise HTTPException(409, "unaudited_success_not_counted")
    body["open"].pop(spec.permit, None)
    body["due"].pop(spec.permit, None)
    counted, changes = current(body, data), []
    if counted:
        changes = engine.observe(ladder, body["state"], spec.outcome, at, pending=len(body["due"]))
        journal(body, changes, at)
    receipt = {
        "permit": spec.permit,
        "outcome": spec.outcome,
        "counted": counted,
        "changes": changes,
        "level": body["state"]["level"],
        "can_execute": False,
    }
    ctx.save(
        permit_row,
        data
        | {
            "state": "closed",
            "outcome": spec.outcome,
            "evidence_sha256": spec.evidence_sha256,
            "closed_us": at,
            "receipt": receipt,
        },
    )
    ctx.save(row, body)
    return receipt


@router.post("/{id}/reset")
def reset(id: Digest, spec: Reset, ctx: Tenant) -> dict[str, Any]:
    """Return to supervision, for a new model revision or by decision. Evidence is not carried."""
    ctx.allow("manager")
    row, body, ladder = load(ctx, id)
    at = time_us(ctx)
    settle(ctx, body, ladder, at)
    change = engine._restart(body["state"], 0, "reset") | {
        "reason": spec.reason,
        "model_revision": spec.model_revision,
    }
    body["model_revision"] = spec.model_revision
    # Outcomes still to come belong to the previous generation: recorded, never counted.
    body["generation"] = body.get("generation", 0) + 1
    body["open"], body["due"] = {**body["open"], **body["due"]}, {}
    journal(body, [change], at)
    ctx.save(row, body)
    return view(ctx, id, body, ladder)


@router.get("/{id}/permits")
def permits(
    id: Digest,
    ctx: Tenant,
    state: Literal["awaiting_approval", "authorized", "redeemed", "closed", "expired"]
    | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    """Newest permits, for approval queues and incident review."""
    ctx.allow("manager")
    body = ctx.get(KIND, id)["body"]
    rows = ctx.sql(
        """SELECT body FROM resources WHERE org=:org AND kind=:kind AND body->>'autonomy'=:id
             AND (cast(:state AS text) IS NULL OR body->>'state'=:state)
           ORDER BY created_at DESC,id LIMIT :n""",
        kind=PERMIT,
        id=id,
        state=state,
        n=limit,
    ).scalars()
    return {"id": id, "permits": [public(ctx, body, p) for p in rows], "can_execute": False}
