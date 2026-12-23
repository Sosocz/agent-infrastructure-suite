"""Rounds of secure aggregation: the host relays signed messages and publishes a noisy total.

The privacy loss is charged when the round opens, so concurrent rounds cannot overspend. It is
given back only if the round ends before the last step, when no total can be computed yet.
Messages are erased when the round ends. The protocol is described in the engine.
"""

from secrets import token_hex
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field

from backend.core import Tenant
from backend.engines import secure_sum as engine
from backend.modules.certification import digest
from backend.modules.privacy import LEDGER
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/datasets", tags=["Dataset Passport"])
ROUND, MESSAGE = "secure_sum", "secure_sum_message"
Step = Literal["keys", "shares", "masked", "confirm", "unmask"]
Index = Annotated[int, Field(strict=True, ge=1, le=engine.MAX_PARTICIPANTS)]
Value = Annotated[int, Field(strict=True, ge=-engine.MAX_VALUE, le=engine.MAX_VALUE)]


class Terms(Input):
    request_id: Id
    # Ed25519 public keys, sorted. Participants compare them with keys they already know.
    participants: list[Digest] = Field(min_length=3, max_length=engine.MAX_PARTICIPANTS)
    threshold: Annotated[int, Field(strict=True, ge=2, le=engine.MAX_PARTICIPANTS)]
    colluders: Annotated[int, Field(strict=True, ge=0, le=engine.MAX_PARTICIPANTS)]
    statistics: list[Id] = Field(min_length=1, max_length=engine.MAX_STATISTICS)
    low: Value
    high: Value
    unit: Id
    sensitivity_squared: Annotated[int, Field(strict=True, ge=1, le=engine.MAX_INT)]
    rho_micro: Annotated[int, Field(strict=True, ge=1, le=100 * engine.MICRO)]


class Close(Input):
    step: Step


class Message(Input):
    step: Step
    sender: Index
    payload: dict[str, Any]
    signature: Annotated[str, Field(pattern=r"^[0-9a-f]{128}$")]


def load(ctx, dataset, id, lock=False):
    row = ctx.get(ROUND, id, lock=lock)
    if row["body"]["terms"]["dataset"] != dataset:
        raise HTTPException(404, "not_found")
    return row


def current(body):
    return engine.STEPS[len(body["sets"])]


def expected(body):
    """Who may answer the current step: those who answered the previous one."""
    if body["sets"]:
        return body["sets"][engine.STEPS[len(body["sets"]) - 1]]
    return list(range(1, len(body["terms"]["participants"]) + 1))


def message_id(round_id, step, sender):
    return f"{round_id}.{step}.{sender}"


def messages(ctx, round_id, step, senders):
    ids = {message_id(round_id, step, i): i for i in senders}
    rows = ctx.sql(
        "SELECT id,body FROM resources WHERE org=:org AND kind=:kind AND id=ANY(:ids)",
        kind=MESSAGE,
        ids=list(ids),
    )
    return {ids[r.id]: r.body for r in rows}


def view(id, body):
    return {
        "id": id,
        "status": body["status"],
        "reason": body.get("reason"),
        "terms": body["terms"],
        "step": current(body) if body["status"] == "open" else None,
        "answered": body["answered"],
        "expected": expected(body) if body["status"] == "open" else [],
        "charged_rho_micro": body["charged_rho_micro"],
        "result": body.get("result"),
        "assumptions": [
            "participants_checked_each_others_keys_outside_this_host",
            "at_most_the_declared_number_of_colluders",
            "inputs_are_not_verified",
            "no_external_cryptographic_review",
        ],
        "can_execute": False,
    }


def finish(ctx, id, body, status, reason=None):
    body.update(status=status, reason=reason, answered=[])
    if status == "failed" and len(body["sets"]) < len(engine.STEPS) - 1:
        row = ctx.get(LEDGER, body["terms"]["dataset"], lock=True)
        ledger = dict(row["body"])
        ledger["spent_rho_micro"] -= body["charged_rho_micro"]
        ledger["releases"] -= 1
        ctx.save(row, ledger)
        body["charged_rho_micro"] = 0
    # Only a digest stays, so that a late retry of an accepted message is still recognized.
    ctx.sql(
        """UPDATE resources SET body=jsonb_build_object('digest',body->'digest')
           WHERE org=:org AND kind=:kind AND id=ANY(:ids)""",
        kind=MESSAGE,
        ids=[
            message_id(id, s, i)
            for s in engine.STEPS
            for i in range(1, len(body["terms"]["participants"]) + 1)
        ],
    )


def publish(ctx, id, body):
    terms, sets = body["terms"], body["sets"]
    plan = engine.read_terms(terms)
    payloads = {
        step: {i: m["payload"] for i, m in messages(ctx, id, step, sets[step]).items()}
        for step in ("keys", "masked", "unmask")
    }
    try:
        values = engine.total(terms, plan, sets, *payloads.values())
    except ValueError as exc:
        reason = str(exc) if isinstance(exc, engine.Refused) else "inconsistent_shares"
        return finish(ctx, id, body, "failed", reason)
    variance = float(plan.share_variance) * len(sets["masked"]) / plan.scale**2
    body["result"] = {
        "scaled_statistics": values,
        "scale": plan.scale,
        "statistics": {name: v / plan.scale for name, v in values.items()},
        "included": sets["masked"],
        "noise": {
            "distribution": "sum_of_discrete_gaussians",
            "half_width_95": 1.96 * variance**0.5 + 1 / plan.scale,
        },
    }
    finish(ctx, id, body, "published")


def advance(ctx, id, body):
    """Close the current step with those who answered."""
    if len(body["answered"]) < body["terms"]["threshold"]:
        return finish(ctx, id, body, "failed", "too_few_participants")
    body["sets"][current(body)] = body["answered"]
    body["answered"] = []
    if len(body["sets"]) == len(engine.STEPS):
        publish(ctx, id, body)


@router.post("/{id}/secure-sums")
def open_round(id: Id, spec: Terms, ctx: Tenant) -> dict[str, Any]:
    """Propose terms and reserve their privacy loss in the ledger of the dataset."""
    ctx.allow("manager")
    row = ctx.get(LEDGER, id, lock=True)
    key = digest([ROUND, ctx.org, id, ctx.source, spec.request_id])
    terms = {"protocol": engine.PROTOCOL, "dataset": id, **spec.model_dump(exclude={"request_id"})}
    old = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id", kind=ROUND, id=key
    ).scalar_one_or_none()
    if old is not None:
        if {k: v for k, v in old["terms"].items() if k != "nonce"} != terms:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return view(key, old)
    terms["nonce"] = token_hex(32)
    try:
        engine.read_terms(terms)
    except engine.Refused as exc:
        raise HTTPException(422, str(exc)) from exc
    ledger = dict(row["body"])
    if ledger["unit"] != spec.unit:
        raise HTTPException(409, "privacy_unit_is_fixed")
    if ledger["spent_rho_micro"] + spec.rho_micro > ledger["rho_micro"]:
        raise HTTPException(409, "privacy_budget_exhausted")
    ledger["spent_rho_micro"] += spec.rho_micro
    ledger["releases"] += 1
    ctx.save(row, ledger)
    body = {
        "terms": terms,
        "status": "open",
        "sets": {},
        "answered": [],
        "charged_rho_micro": spec.rho_micro,
    }
    ctx.create(ROUND, body, id=key)
    return view(key, body)


@router.get("/{id}/secure-sums/{round_id}")
def read_round(id: Id, round_id: Digest, ctx: Tenant) -> dict[str, Any]:
    """State of a round, and its total once published."""
    ctx.allow("manager", "reader", "agent")
    return view(round_id, load(ctx, id, round_id)["body"])


@router.get("/{id}/secure-sums/{round_id}/inbox")
def inbox(
    id: Id,
    round_id: Digest,
    sender: Annotated[int, Query(ge=1, le=engine.MAX_PARTICIPANTS)],
    ctx: Tenant,
) -> dict[str, Any]:
    """What one participant needs for the open step. Null when nothing is expected from it."""
    ctx.allow("manager", "agent")
    # A shared lock: a step cannot close and erase its messages while they are read.
    ctx.sql(
        "SELECT 1 FROM resources WHERE org=:org AND kind=:kind AND id=:id FOR SHARE",
        kind=ROUND,
        id=round_id,
    )
    body = load(ctx, id, round_id)["body"]
    if body["status"] != "open":
        return {"status": body["status"], "step": None, "inbox": None}
    step, sets, content = current(body), body["sets"], None
    if sender in expected(body) and sender not in body["answered"]:
        if step == "keys":
            content = {}
        elif step == "shares":
            content = {
                "keys": {
                    str(i): {"payload": m["payload"], "signature": m["signature"]}
                    for i, m in messages(ctx, round_id, "keys", sets["keys"]).items()
                }
            }
        elif step == "masked":
            others = [i for i in sets["shares"] if i != sender]
            content = {
                "shares": {
                    str(i): m["payload"]["to"][str(sender)]
                    for i, m in messages(ctx, round_id, "shares", others).items()
                }
            }
        elif step == "confirm":
            content = {"masked": sets["masked"]}
        else:
            content = {
                "confirm": {
                    str(i): m["signature"]
                    for i, m in messages(ctx, round_id, "confirm", sets["confirm"]).items()
                }
            }
    return {"status": "open", "step": step, "inbox": content}


@router.post("/{id}/secure-sums/{round_id}/messages")
def send(id: Id, round_id: Digest, spec: Message, ctx: Tenant) -> dict[str, Any]:
    """Accept one signed answer. The step closes by itself when everyone expected has answered."""
    ctx.allow("manager", "agent")
    row = load(ctx, id, round_id, lock=True)
    body = dict(row["body"])
    terms = body["terms"]
    if spec.sender > len(terms["participants"]):
        raise HTTPException(422, "unknown_sender")
    ident = message_id(round_id, spec.step, spec.sender)
    try:
        mark = digest(spec.model_dump())
    except ValueError as exc:  # not a finite number, or not valid Unicode
        raise HTTPException(422, "invalid_payload") from exc
    accepted = {"accepted": True, "can_execute": False}
    old = messages(ctx, round_id, spec.step, [spec.sender]).get(spec.sender)
    if old is not None:
        if old["digest"] != mark:
            raise HTTPException(409, "already_answered")
        ctx.replay = True
        return accepted
    if body["status"] != "open" or spec.step != current(body) or spec.sender not in expected(body):
        raise HTTPException(409, "step_not_open")
    try:
        engine.verify(
            terms, engine.read_terms(terms), spec.step, spec.sender, spec.payload, spec.signature
        )
        engine.check_payload(terms, body["sets"], spec.step, spec.sender, spec.payload)
    except engine.Refused as exc:
        raise HTTPException(422, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, "invalid_payload") from exc
    stored = {"payload": spec.payload, "signature": spec.signature, "digest": mark}
    ctx.create(MESSAGE, stored, id=ident)
    body["answered"] = sorted([*body["answered"], spec.sender])
    if body["answered"] == expected(body):
        advance(ctx, round_id, body)
    ctx.save(row, body)
    return accepted


@router.post("/{id}/secure-sums/{round_id}/close")
def close(id: Id, round_id: Digest, spec: Close, ctx: Tenant) -> dict[str, Any]:
    """Go on with those who answered. Below the threshold the round fails."""
    ctx.allow("manager")
    row = load(ctx, id, round_id, lock=True)
    body = dict(row["body"])
    if body["status"] != "open" or spec.step != current(body):
        raise HTTPException(409, "step_not_open")
    advance(ctx, round_id, body)
    ctx.save(row, body)
    return view(round_id, body)
