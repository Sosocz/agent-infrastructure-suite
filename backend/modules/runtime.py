"""Observed facts and internal, transactional Verify authorizations."""

import json
from typing import Annotated, Any, Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, HTTPException
from pydantic import ConfigDict, Field, StrictInt, StrictStr, model_validator

from backend.attestations import ObservedScope
from backend.core import Tenant
from backend.engines.keys import signing_key
from backend.modules.assurance import Key, engine
from backend.modules.certification import digest
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/verify/runtime", tags=["Verify"])
Millis = Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]


class Fact(Input):
    item: Id
    scope: ObservedScope
    seq: Annotated[int, Field(strict=True, ge=1, le=4096)]
    at_ms: Millis
    kind: Literal[
        "approval_observed",
        "cancel_requested",
        "intent_changed",
        "dispatched",
        "timeout",
        "applied",
        "refused",
    ]
    binding_sha256: Digest
    expires_ms: Millis | None = None

    @model_validator(mode="after")
    def expiry(self):
        if (self.kind == "approval_observed") != (self.expires_ms is not None):
            raise ValueError("Only an approval observation requires an expiry")
        return self


def initial():
    return {
        "seq": 0,
        "at_ms": 0,
        "expiry": None,
        "invalidated": False,
        "dispatched": False,
        "effect": "UNOBSERVED",
        "violation": None,
        "scope": "observed_prefix_only",
    }


def advance(state, fact, expected):
    """Bounded-state monitor over a contiguous prefix. The first violation is sticky."""
    if fact.seq != state["seq"] + 1 or fact.at_ms < state["at_ms"]:
        raise HTTPException(409, "out_of_order")
    s = state | {"seq": fact.seq, "at_ms": fact.at_ms}
    event = fact.kind
    problem = None
    if fact.binding_sha256 != expected:
        problem = "binding_mismatch"
        if event == "dispatched":
            s.update(dispatched=True, effect="UNKNOWN")
    elif event == "approval_observed":
        if s["dispatched"] or s["invalidated"] or s["expiry"] is not None:
            problem = "unexpected_approval"
        else:
            s["expiry"] = fact.expires_ms
    elif event in ("cancel_requested", "intent_changed"):
        s["invalidated"] = True
    elif event == "dispatched":
        if s["dispatched"]:
            problem = "duplicate_dispatch"
            s["effect"] = "UNKNOWN"
        elif s["invalidated"] or s["expiry"] is None or fact.at_ms >= s["expiry"]:
            problem = "dispatch_without_live_approval"
        s.update(dispatched=True, effect="UNKNOWN")
    elif not s["dispatched"]:
        problem = "outcome_without_dispatch"
        s["effect"] = "UNKNOWN"
    elif event in ("applied", "refused"):
        if s["effect"] not in ("UNKNOWN", event.upper()):
            problem = "contradictory_outcomes"
        s["effect"] = event.upper()
    # A timeout never negates an observed result. Ambiguous histories stay unknown.
    s["violation"] = state["violation"] or problem
    if s["violation"]:
        s["effect"] = "UNKNOWN"
    return s


@router.post("/{job}/observe")
def observe(job: Key, fact: Fact, ctx: Tenant) -> dict[str, Any]:
    """Append one externally observed fact. This operation never approves or dispatches."""
    ctx.allow("observer")
    body = engine(ctx, "verify").get("job", job, lock=True)["body"]
    if body.get("observer") != ctx.source:
        raise HTTPException(403, "observer_not_assigned")
    if body["scope"] != fact.scope.model_dump() or fact.item not in body["audit_manifest"]:
        raise HTTPException(409, "scope_mismatch")
    key = digest([job, fact.item])
    event_id = key + "." + str(fact.seq)
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind='runtime_event' AND id=:id", id=event_id
    ).scalar_one_or_none()
    payload = fact.model_dump()
    if previous:
        if previous["fact"] != payload:
            raise HTTPException(409, "sequence_conflict")
        ctx.replay = True
        return previous["receipt"]
    current = (
        ctx.sql(
            "SELECT * FROM resources WHERE org=:org AND kind='runtime_state' AND id=:id", id=key
        )
        .mappings()
        .one_or_none()
    )
    result = advance(
        current["body"] if current else initial(), fact, body["audit_manifest"][fact.item]
    )
    if current:
        ctx.save(current, result)
    else:
        ctx.create("runtime_state", result, id=key)
    ctx.create("runtime_event", {"fact": payload, "receipt": result}, id=event_id)
    return result


@router.get("/{job}/status")
def status(job: Key, item: Id, ctx: Tenant) -> dict[str, Any]:
    """Current observation only. Unknown effects require external reconciliation."""
    ctx.allow("manager")
    body = engine(ctx, "verify").get("job", job)["body"]
    if item not in body["audit_manifest"]:
        raise HTTPException(404, "not_found")
    return (
        ctx.sql(
            "SELECT body FROM resources WHERE org=:org AND kind='runtime_state' AND id=:id",
            id=digest([job, item]),
        ).scalar_one_or_none()
        or initial()
    )


# Internal connector protocol. Call each transition in a separate authenticated
# transaction. Only the return of a committed reserve_send authorizes one I/O.
class Intent(Input):
    model_config = ConfigDict(str_strip_whitespace=False, frozen=True)
    action: Id
    target: Id
    version: Id
    policy: Digest
    provider: Id
    provider_key: Digest
    parameters: dict[Id, StrictStr | StrictInt] = Field(max_length=128)
    compensates: Id | None = None

    @model_validator(mode="after")
    def bounded(self):
        for value in self.parameters.values():
            if isinstance(value, int) and abs(value) >= 2**53:
                raise ValueError("unsafe_integer")
            if isinstance(value, str) and len(value) > 4096:
                raise ValueError("parameter_too_long")
        return self


def _principal(ctx, identity, role):
    if (
        "verify" not in ctx.grants
        or not ctx.sql(
            """SELECT 1 FROM api_keys WHERE org=:org AND id=:identity AND role=:role
        AND NOT revoked AND 'verify'=ANY(modules) FOR SHARE""",
            identity=identity,
            role=role,
        ).first()
    ):
        raise HTTPException(403, "inactive_principal")


def approve(ctx, approval: str, actor: str, intent: Intent, expires_ms: int):
    ctx.allow("manager")
    _principal(ctx, ctx.source, "manager")
    _principal(ctx, actor, "agent")
    if type(expires_ms) is not int or not 0 < expires_ms < 2**53:
        raise HTTPException(422, "invalid_expiry")
    if intent.compensates is not None:
        previous = ctx.get("verify_operation", intent.compensates)["body"]
        if previous["state"] != "confirmed":
            raise HTTPException(409, "unconfirmed_effect")
    if not isinstance(approval, str) or not 1 <= len(approval) <= 128:
        raise HTTPException(422, "invalid_approval")
    intent = Intent.model_validate(intent.model_dump())
    body = {
        "organization": ctx.org,
        "approval": approval,
        "actor": actor,
        "approver": ctx.source,
        "intent": intent.model_dump(),
        "expires_ms": expires_ms,
    }
    binding = digest(["ais.intent.v1", body])
    ctx.create("verify_approval", body | {"binding": binding, "revoked": False}, id=approval)
    return binding


def revoke_approval(ctx, approval):
    ctx.allow("manager")
    _principal(ctx, ctx.source, "manager")
    row = ctx.get("verify_approval", approval, lock=True)
    ctx.save(row, row["body"] | {"revoked": True})


def _approval(ctx, approval, intent):
    ctx.allow("agent")
    _principal(ctx, ctx.source, "agent")
    row = ctx.get("verify_approval", approval, lock=True)
    body = row["body"]
    if body["actor"] != ctx.source:
        raise HTTPException(403, "wrong_actor")
    if digest(body["intent"]) != digest(intent.model_dump()):
        raise HTTPException(409, "intent_changed")
    return row


def _live(ctx, body):
    _principal(ctx, body["approver"], "manager")
    if (
        body["revoked"]
        or ctx.sql(
            "SELECT extract(epoch FROM clock_timestamp()) * 1000 >= :expiry",
            expiry=body["expires_ms"],
        ).scalar_one()
    ):
        raise HTTPException(409, "approval_inactive")


def consume(ctx, approval, intent):
    row = _approval(ctx, approval, intent)
    body = row["body"]
    if "operation" in body:
        ctx.replay = True
        return body["operation"]
    _live(ctx, body)
    operation = digest(["ais.operation.v1", ctx.org, approval])
    ctx.create(
        "verify_operation",
        {
            "approval": approval,
            "binding": body["binding"],
            "epoch": 0,
            "state": "ready",
            "provider_idempotency_key": operation,
        },
        id=operation,
    )
    ctx.save(row, body | {"operation": operation})
    return operation


def _ready(ctx, approval, intent, epoch):
    body = _approval(ctx, approval, intent)["body"]
    if "operation" not in body:
        raise HTTPException(409, "unclaimed_approval")
    row = ctx.get("verify_operation", body["operation"], lock=True)
    state = row["body"]
    if type(epoch) is not int or state["epoch"] != epoch or state["state"] != "ready":
        raise HTTPException(409, "operation_unavailable")
    _live(ctx, body)
    return row


def fence_worker(ctx, approval, intent, epoch):
    row = _ready(ctx, approval, intent, epoch)
    ctx.save(row, row["body"] | {"epoch": epoch + 1})
    return epoch + 1


def reserve_send(ctx, approval, intent, epoch):
    row = _ready(ctx, approval, intent, epoch)
    if not epoch:
        raise HTTPException(409, "worker_required")
    approval_body = ctx.get("verify_approval", approval)["body"]
    attempt = row["body"] | {
        "state": "unknown",
        "operation": row["id"],
        "organization": ctx.org,
        "actor": ctx.source,
        "approver": approval_body["approver"],
        "intent": approval_body["intent"],
        "expires_ms": approval_body["expires_ms"],
    }
    ctx.create("verify_attempt", attempt, id=row["id"])
    ctx.save(row, row["body"] | {"state": "unknown"})
    return attempt


def proof_bytes(attempt, outcome):
    if outcome not in ("confirmed", "rejected"):
        raise ValueError("final_provider_outcome_required")
    return json.dumps(
        ["ais.provider.v1", attempt, outcome],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def verify_proof(attempt, outcome, signature, trusted_key):
    """The verifier supplies the independently trusted provider public key."""
    if trusted_key.public_bytes_raw().hex() != attempt["intent"]["provider_key"]:
        raise ValueError("provider_mismatch")
    signing_key(trusted_key.public_bytes_raw()).verify(signature, proof_bytes(attempt, outcome))


def reconcile(ctx, operation, outcome, signature):
    ctx.allow("manager")
    _principal(ctx, ctx.source, "manager")
    row = ctx.get("verify_operation", operation, lock=True)
    attempt = ctx.get("verify_attempt", operation)["body"]
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(attempt["intent"]["provider_key"]))
    try:
        verify_proof(attempt, outcome, signature, key)
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise HTTPException(409, "invalid_provider_proof") from exc
    state = row["body"]
    if state["state"] == outcome:
        ctx.replay = True
        return state
    if state["state"] != "unknown":
        raise HTTPException(409, "conflicting_provider_proof")
    result = state | {"state": outcome, "signature": signature.hex()}
    ctx.save(row, result)
    return result


def dispatch_once(transaction, approval, intent, epoch, send_once, *, before_send_commit=None):
    """Commit a reservation before invoking a trusted, retry-free connector.

    transaction() must yield a fresh authenticated actor context, committing
    on normal exit. Exceptions propagate. Reconcile separately as manager.
    """
    with transaction() as ctx:
        attempt = reserve_send(ctx, approval, intent, epoch)
        if before_send_commit is not None:
            before_send_commit(ctx, attempt)
    return send_once(attempt)
