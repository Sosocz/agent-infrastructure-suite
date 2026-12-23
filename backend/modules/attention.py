"""Durable attention budgets and prioritized delivery through existing Sync messages.

Two disciplines share the queue. `strict` serves the highest priority first inside a fixed window:
sustained urgent load starves the rest, and two budgets can meet at a window boundary. `fair` gives
every priority a weighted share (start-time fair queueing) of a token bucket, so the wait of a
request has a bound that other priorities cannot raise. The bound is proved in
research/program/attention_t98.py and checked in tests/api/test_attention.py.
"""

import json
from collections import deque
from datetime import datetime
from fractions import Fraction
from math import ceil, lcm
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, Field

from backend.core import Tenant
from backend.modules import sync
from backend.modules.certification import digest
from backend.modules.flow import us
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/sync/attention", tags=["Sync"])
POLICY = "attention_policy_v1"
REQUEST = "attention_request_v1"
Positive = Annotated[int, Field(strict=True, ge=1, le=1000000)]
MAX_PENDING = 512
RESERVED = MAX_PENDING // 10  # fair only: a class with fewer pending requests is never refused
TICK = lcm(*range(1, 11))  # divisible by every weight, so virtual time stays an integer


class Policy(Input):
    workspace: sync.Key
    budget: Positive
    interval_seconds: Annotated[int, Field(strict=True, ge=1, le=86400)]
    # fair: at most budget * (1 + t / interval_seconds) is delivered over any duration t.
    discipline: Literal["strict", "fair"] = "strict"


class Request(Input):
    request_id: sync.Name
    workspace: sync.Key
    recipient: sync.Key
    text: str = Field(min_length=1, max_length=1024, pattern=r"^[^\x00]+$")
    priority: Annotated[int, Field(strict=True, ge=0, le=9)]
    cost: Positive
    deadline: AwareDatetime


class Drain(Input):
    workspace: sync.Key


class PreviewEscalation(Input):
    request_id: sync.Name
    workspace: sync.Key
    recipient: sync.Key
    priority: Annotated[int, Field(strict=True, ge=0, le=9)]
    cost: Positive
    deadline: AwareDatetime
    preview_id: Digest
    alternative: Id
    scenario: Id


def lock(ctx, workspace, recipient):
    ident = digest([POLICY, workspace, recipient])
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token=ident)
    return ident


def weight(priority):
    return priority + 1


def strict(policy, queue, clock):
    """Fixed window. `queue` is sorted by priority, then deadline. Cheaper requests may pass."""
    if (clock - datetime.fromisoformat(policy["window_start"])).total_seconds() >= policy[
        "interval_seconds"
    ]:
        policy.update(window_start=clock.isoformat(), spent=0)
    chosen = []
    for row in queue:
        cost = row["body"]["request"]["cost"]
        if cost + policy["spent"] <= policy["budget"]:
            policy["spent"] += cost
            chosen.append(row)
    return chosen, max(0, policy["budget"] - policy["spent"])


def fair(policy, queue, clock):
    """Start-time fair queueing between priorities, in arrival order within one, on a token bucket.

    `full_us` is the instant at which the bucket is full again. `lag` is how far the next start tag
    of a priority is ahead of virtual time, which restarts at 0 on every call. An unaffordable
    head stops the drain: letting cheaper requests pass would starve expensive ones.
    """
    budget, window = policy["budget"], policy["interval_seconds"] * 1_000_000
    full = max(policy["full_us"], us(clock))
    credit = (window - (full - us(clock))) * budget  # in cost * window units
    lag = {int(p): tag for p, tag in policy["lag"].items()}
    waiting = {}
    for row in sorted(queue, key=lambda r: (r["created_at"], r["id"])):
        waiting.setdefault(row["body"]["request"]["priority"], deque()).append(row)
    chosen, spent, virtual = [], 0, 0
    while waiting:
        start, p = min((max(virtual, lag.get(p, 0)), -p) for p in waiting)
        p = -p
        # A request admitted under a larger budget takes the whole bucket instead of blocking.
        cost = min(waiting[p][0]["body"]["request"]["cost"], budget)
        if (spent + cost) * window > credit:
            break
        spent += cost
        virtual, lag[p] = start, start + cost * (TICK // weight(p))
        chosen.append(waiting[p].popleft())
        if not waiting[p]:
            del waiting[p]
    policy["full_us"] = full + ceil(Fraction(spent * window, budget))
    policy["lag"] = {str(p): tag - virtual for p, tag in sorted(lag.items()) if tag > virtual}
    # Everything chosen is delivered together: the urgent part is read first.
    chosen.sort(key=lambda r: -r["body"]["request"]["priority"])
    return chosen, max(0, credit - spent * window) // window


def owed(policy, clock):
    """Attention already consumed and not yet given back by time, in cost units."""
    if policy.get("discipline") == "fair":
        busy = max(0, policy["full_us"] - us(clock))
        return Fraction(busy * policy["budget"], policy["interval_seconds"] * 1_000_000)
    age = (clock - datetime.fromisoformat(policy["window_start"])).total_seconds()
    return policy["spent"] if age < policy["interval_seconds"] else 0


@router.post("/policy")
def set_policy(spec: Policy, ctx: Tenant) -> dict:
    ctx.allow("manager")
    sync.member(ctx, spec.workspace)
    ident = lock(ctx, spec.workspace, ctx.source)
    row = ctx.sql(
        "SELECT id FROM resources WHERE org=:org AND kind=:kind AND id=:id", kind=POLICY, id=ident
    ).first()
    clock = sync.now(ctx)
    body = {**spec.model_dump(), "recipient": ctx.source}
    old = ctx.get(POLICY, ident) if row else None
    # A policy change never refunds already consumed attention.
    debt = owed(old["body"], clock) if old else 0
    if spec.discipline == "fair":
        wait = Fraction(debt * spec.interval_seconds * 1_000_000, spec.budget)
        body.update(full_us=us(clock) + ceil(wait), lag=old["body"].get("lag", {}) if old else {})
    elif old and old["body"].get("discipline", "strict") == "strict":
        body.update(spent=old["body"]["spent"], window_start=old["body"]["window_start"])
    else:
        body.update(spent=ceil(debt), window_start=clock.isoformat())
    if old:
        ctx.save(old, body)
    else:
        ctx.create(POLICY, body, id=ident)
    return body


@router.post("")
def request_attention(spec: Request, ctx: Tenant) -> dict:
    ctx.allow("manager", "agent", "reviewer")
    members = sync.member(ctx, spec.workspace)
    if spec.recipient not in members:
        raise HTTPException(422, "recipient_not_member")
    lock(ctx, spec.workspace, spec.recipient)
    ident = digest([REQUEST, ctx.org, ctx.source, spec.request_id])
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token=ident)
    payload = spec.model_dump(mode="json")
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
        kind=REQUEST,
        id=ident,
    ).scalar_one_or_none()
    if previous:
        if previous["request"] != payload:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return {"id": ident, "state": previous["state"]}
    policy = ctx.get(POLICY, digest([POLICY, spec.workspace, spec.recipient]))["body"]
    if spec.cost > policy["budget"]:
        raise HTTPException(422, "request_exceeds_budget")
    if spec.deadline <= sync.now(ctx):
        raise HTTPException(422, "deadline_passed")
    pending, same = ctx.sql(
        "SELECT count(*),count(*) FILTER (WHERE (body->'request'->>'priority')::int=:priority) FROM resources WHERE org=:org AND kind=:kind AND body->>'state'='pending' AND body->'request'->>'workspace'=:workspace AND body->'request'->>'recipient'=:recipient",
        kind=REQUEST,
        workspace=spec.workspace,
        recipient=spec.recipient,
        priority=spec.priority,
    ).one()
    reserved = policy.get("discipline") == "fair" and same < RESERVED
    if pending >= MAX_PENDING and not reserved:
        raise HTTPException(429, "attention_queue_full")
    ctx.create(REQUEST, {"request": payload, "requester": ctx.source, "state": "pending"}, id=ident)
    return {"id": ident, "state": "pending"}


def append_notifications(ctx, workspace, events):
    # Same lock as Sync.transition(Message). Sequence allocation follows the order of `events`.
    ctx.allow("manager")
    sync.member(ctx, workspace, lock=True)
    inserted = ctx.sql(
        """INSERT INTO sync_events(org,source,request_id,fingerprint,workspace,op,receipt)
           SELECT :org,:source,e->'receipt'->>'request_id',e->>'fp',:workspace,
                  'send_message',e->'receipt'
           FROM jsonb_array_elements(cast(:events AS jsonb)) WITH ORDINALITY AS rows(e,pos)
           ORDER BY pos ON CONFLICT DO NOTHING""",
        workspace=workspace,
        events=json.dumps(events),
    )
    if inserted.rowcount != len(events):
        raise HTTPException(409, "queue_event_conflict")


@router.post("/drain")
def drain(spec: Drain, ctx: Tenant) -> dict:
    ctx.allow("manager")
    sync.member(ctx, spec.workspace)
    ident = lock(ctx, spec.workspace, ctx.source)
    policy_row = ctx.get(POLICY, ident)
    policy = dict(policy_row["body"])
    clock = sync.now(ctx)
    rows = (
        ctx.sql(
            "SELECT * FROM resources WHERE org=:org AND kind=:kind AND body->>'state'='pending' AND body->'request'->>'workspace'=:workspace AND body->'request'->>'recipient'=:recipient ORDER BY (body->'request'->>'priority')::int DESC,(body->'request'->>'deadline')::timestamptz,created_at,id",
            kind=REQUEST,
            workspace=spec.workspace,
            recipient=ctx.source,
        )
        .mappings()
        .all()
    )
    events, updates = [], []

    def change(row, **fields):
        data = {**row["body"], **fields}
        updates.append({"id": row["id"], "version": row["version"], "body": data})

    late = [datetime.fromisoformat(r["body"]["request"]["deadline"]) <= clock for r in rows]
    expired = [r for r, passed in zip(rows, late, strict=True) if passed]
    live = [r for r, passed in zip(rows, late, strict=True) if not passed]
    for row in expired:
        change(row, state="expired")
    discipline = fair if policy.get("discipline") == "fair" else strict
    chosen, remaining = discipline(policy, live, clock)
    for row in chosen:
        requester = row["body"].get("requester")
        receipt = {
            "op": "send_message",
            # Public request IDs exclude ':'. Only the queue may write into this namespace.
            "request_id": "attention:" + row["id"],
            "workspace": spec.workspace,
            "sender": ctx.source,
            "to": ctx.source,
            "kind": "attention",
            "attention_id": row["id"],
            "requester": requester,
            "text": f"Attention request {row['id']}, requester={requester or 'unknown'}. Untrusted requester text follows. This is not an approval.\n{row['body']['request']['text']}",
        }
        events.append({"receipt": receipt, "fp": digest([REQUEST, receipt])})
        change(row, state="notified", receipt=receipt)
    if events:
        append_notifications(ctx, spec.workspace, events)
    if updates:
        changed = ctx.sql(
            """UPDATE resources AS r SET body=u.body, version=r.version+1
               FROM jsonb_to_recordset(cast(:updates AS jsonb)) AS u(id text,version int,body jsonb)
               WHERE r.org=:org AND r.kind=:kind AND r.id=u.id AND r.version=u.version
               AND r.body->>'state'='pending'""",
            updates=json.dumps(updates),
            kind=REQUEST,
        )
        if changed.rowcount != len(updates):
            raise HTTPException(409, "queue_changed")
    if policy != policy_row["body"]:
        ctx.save(policy_row, policy)
    return {
        "delivered": [row["id"] for row in chosen],
        "expired": [row["id"] for row in expired],
        "remaining_budget": remaining,
        "approval_granted": False,
    }


@router.post("/from-preview")
def escalate_preview(spec: PreviewEscalation, ctx: Tenant) -> dict:
    ctx.allow("manager")
    if "audit" not in ctx.grants:
        raise HTTPException(403, "audit_grant_required")
    source = ctx.get("audit", spec.preview_id)["body"]["result"]
    if source.get("operation") != "preview_v1":
        raise HTTPException(422, "not_a_preview")
    case = source["alternatives"].get(spec.alternative, {}).get(spec.scenario)
    if case is None:
        raise HTTPException(422, "unknown_preview_scenario")
    if case["state"] not in {"blocked", "failed", "partial"}:
        raise HTTPException(409, "preview_requires_no_escalation")
    text = f"Preview {spec.preview_id} alternative {spec.alternative} scenario {spec.scenario} is {case['state']}. Revalidation is required before any effect."
    receipt = request_attention(
        Request(**spec.model_dump(exclude={"preview_id", "alternative", "scenario"}), text=text),
        ctx,
    )
    return {
        **receipt,
        "preview_id": spec.preview_id,
        "alternative": spec.alternative,
        "scenario": spec.scenario,
        "approval_granted": False,
    }
