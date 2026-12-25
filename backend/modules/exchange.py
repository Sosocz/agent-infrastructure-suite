"""Voluntary atomic exchange of Sync leases. No file, money or external action."""

import json
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import Field

from backend.core import Tenant
from backend.engines.exchange import trading_cycles
from backend.modules import sync
from backend.modules.certification import digest
from backend.schemas import Digest, Input

router = APIRouter(prefix="/sync/exchanges", tags=["Sync"])
BOARD = "sync_exchange_board_v1"
OFFER = "sync_exchange_offer_v1"
RECEIPT = "sync_exchange_receipt_v1"


class Offer(Input):
    request_id: sync.Name
    resource: sync.Path
    epoch: sync.Number
    wants: list[sync.Path] = Field(min_length=1, max_length=64)


def board(ctx, workspace):
    ctx.allow("agent", "manager")
    sync.member(ctx, workspace)
    return sync.upsert(ctx, BOARD, workspace, {"offers": {}})


def eligible(offer, lease, clock):
    return (
        lease
        and lease["resource"] == offer["resource"]
        and lease["owner"] == offer["owner"]
        and lease["epoch"] == offer["epoch"]
        and lease["expires_at"]
        and datetime.fromisoformat(lease["expires_at"]) > clock
    )


@router.post("/{workspace}/offers")
def publish(workspace: sync.Key, spec: Offer, ctx: Tenant) -> dict:
    """Rank strictly preferred leases. Only the current holder may offer a lease."""
    if spec.resource in spec.wants or len(set(spec.wants)) != len(spec.wants):
        raise HTTPException(422, "strict_preferences_required")
    row = board(ctx, workspace)
    offers = row["body"]["offers"]
    oid = digest([OFFER, workspace, ctx.source, spec.request_id])
    offer = spec.model_dump() | {"owner": ctx.source, "id": oid}
    old = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id", kind=OFFER, id=oid
    ).scalar_one_or_none()
    if old is not None:
        if old != offer:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return {"id": oid, "active": offers.get(ctx.source, {}).get("id") == oid}
    if ctx.source in offers:
        raise HTTPException(409, "withdraw_previous_offer")
    lease = sync.lock_reservations(ctx, workspace, [spec.resource], create=False)[0]["body"]
    if not eligible(offer, lease, sync.now(ctx)):
        raise HTTPException(409, "reservation_lost")
    ctx.create(OFFER, offer, id=oid)
    offers[ctx.source] = offer
    ctx.save(row, row["body"])
    return {"id": oid, "active": True}


@router.post("/{workspace}/offers/{offer_id}/withdraw")
def withdraw(workspace: sync.Key, offer_id: Digest, ctx: Tenant) -> dict:
    """Withdraw this exact offer and its vote before settlement."""
    row = board(ctx, workspace)
    offers = row["body"]["offers"]
    if offers.get(ctx.source, {}).get("id") != offer_id:
        raise HTTPException(409, "offer_not_current")
    del offers[ctx.source]
    ctx.save(row, row["body"])
    return {"id": offer_id, "active": False}


def proposals(ctx, workspace, offers):
    if not offers:
        return []
    ids = [sync.resource_id(workspace, o["resource"]) for o in offers.values()]
    leases = {
        body["resource"]: body
        for body in ctx.sql(
            """SELECT r.body FROM resources r JOIN api_keys k
               ON k.org=r.org AND k.id=r.body->>'owner'
               WHERE r.org=:org AND r.kind='sync_reservation' AND r.id=ANY(:ids)
               AND k.id=ANY(:actors) AND NOT k.revoked AND 'sync'=ANY(k.modules) AND k.role IN ('agent','manager')""",
            ids=ids,
            actors=sorted(offers),
        ).scalars()
    }
    clock = sync.now(ctx)
    live = {
        actor: o for actor, o in offers.items() if eligible(o, leases.get(o["resource"]), clock)
    }
    plans = []
    for ring in trading_cycles(live):
        moves = []
        for i, actor in enumerate(ring):
            offer = live[actor]
            moves.append(
                {
                    "from": actor,
                    "to": ring[i - 1],
                    "resource": offer["resource"],
                    "epoch": offer["epoch"],
                    "offer": offer["id"],
                    "expires_at": leases[offer["resource"]]["expires_at"],
                }
            )
        ident = digest([RECEIPT, workspace, moves])
        plans.append(
            {
                "id": ident,
                "moves": moves,
                "accepted": [a for a in ring if live[a].get("accepted") == ident],
            }
        )
    return plans


@router.get("/{workspace}")
def discover(workspace: sync.Key, ctx: Tenant) -> dict:
    """Return only the caller's proposals and current offer. No assignment until unanimous consent."""
    ctx.allow("agent", "manager")
    sync.member(ctx, workspace)
    state = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
        kind=BOARD,
        id=workspace,
    ).scalar_one_or_none()
    offers = state["offers"] if state else {}
    items = proposals(ctx, workspace, offers) if ctx.source in offers else []
    return {
        "offer": offers.get(ctx.source),
        "cycles": [p for p in items if any(m["from"] == ctx.source for m in p["moves"])],
    }


def settled(ctx, workspace, cycle):
    body = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
        kind=RECEIPT,
        id=cycle,
    ).scalar_one_or_none()
    if body and (body["workspace"] != workspace or ctx.source not in body["accepted"]):
        raise HTTPException(404, "not_found")
    return body


@router.get("/{workspace}/{cycle}")
def verify(workspace: sync.Key, cycle: Digest, ctx: Tenant) -> dict:
    """Historical receipt. Check live reservations before using the new epoch."""
    ctx.allow("agent", "manager")
    sync.member(ctx, workspace)
    receipt = settled(ctx, workspace, cycle)
    if not receipt:
        raise HTTPException(404, "not_found")
    return receipt


def transfer(ctx, workspace, plan):
    actors = sorted(plan["accepted"])
    active = ctx.sql(
        """SELECT id FROM api_keys WHERE org=:org AND id=ANY(:ids) AND NOT revoked
           AND 'sync'=ANY(modules) AND role IN ('agent','manager') ORDER BY id FOR SHARE""",
        ids=actors,
    ).all()
    if len(active) != len(actors):
        raise HTTPException(409, "participant_unavailable")
    by_name = {m["resource"]: m for m in plan["moves"]}
    rows = sync.lock_reservations(ctx, workspace, sorted(by_name), create=False)
    clock = sync.now(ctx)
    updates = []
    for row in rows:
        lease = row["body"]
        move = by_name[lease["resource"]]
        if (
            lease["owner"] != move["from"]
            or lease["epoch"] != move["epoch"]
            or lease["expires_at"] != move["expires_at"]
            or datetime.fromisoformat(lease["expires_at"]) <= clock
            or lease["epoch"] >= 2**53 - 1
        ):
            raise HTTPException(409, "reservation_lost")
        new = lease | {"owner": move["to"], "epoch": move["epoch"] + 1, "purpose": None}
        new["first_epoch"] = new["epoch"]
        updates.append({"id": row["id"], "version": row["version"], "body": new})
    changed = ctx.sql(
        """UPDATE resources AS r SET body=u.body, version=r.version+1
           FROM jsonb_to_recordset(cast(:updates AS jsonb)) AS u(id text,version int,body jsonb)
           WHERE r.org=:org AND r.kind='sync_reservation' AND r.id=u.id AND r.version=u.version
           AND (r.body->>'expires_at')::timestamptz>clock_timestamp()""",
        updates=json.dumps(updates),
    )
    if changed.rowcount != len(updates):
        raise HTTPException(409, "reservation_lost")
    receipt = plan | {
        "workspace": workspace,
        "settled": True,
        "checked_at": clock.isoformat(),
        "held": [u["body"] for u in updates],
    }
    ctx.create(RECEIPT, receipt, id=plan["id"])
    return receipt


@router.post("/{workspace}/{cycle}/accept")
def accept(workspace: sync.Key, cycle: Digest, ctx: Tenant) -> dict:
    """Consent to the complete named cycle. The final vote atomically rotates live leases."""
    row = board(ctx, workspace)
    old = settled(ctx, workspace, cycle)
    if old:
        ctx.replay = True
        return old
    offers = row["body"]["offers"]
    plan = next((p for p in proposals(ctx, workspace, offers) if p["id"] == cycle), None)
    if not plan or not any(m["from"] == ctx.source for m in plan["moves"]):
        raise HTTPException(409, "proposal_unavailable")
    if ctx.source in plan["accepted"]:
        ctx.replay = True
        return plan | {"settled": False}
    offers[ctx.source]["accepted"] = cycle
    plan["accepted"].append(ctx.source)
    plan["accepted"].sort()
    if len(plan["accepted"]) == len(plan["moves"]):
        result = transfer(ctx, workspace, plan)
        for actor in plan["accepted"]:
            del offers[actor]
    else:
        result = plan | {"settled": False}
    ctx.save(row, row["body"])
    return result
