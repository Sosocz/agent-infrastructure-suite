from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime, Field

from backend.core import Tenant
from backend.engines import knowledge
from backend.responses import Created, Page
from backend.schemas import Id, Input

router = APIRouter(prefix="/knowledge", tags=["Knowledge Expiration"])


@router.get("")
def list_knowledge(
    ctx: Tenant,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> Page:
    """Knowledge sources, newest first."""
    return ctx.page("source", limit, offset)


class Interval(Input):
    valid_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None

    def bounds(self, now):
        if self.valid_until and self.valid_until <= (
            self.valid_from or datetime.fromisoformat(now)
        ):
            raise HTTPException(422, "empty_validity")
        return self.model_dump(
            mode="json", include={"valid_from", "valid_until"}, exclude_none=True
        )


class Refresh(Interval):
    version: Id


class Source(Refresh):
    source: Id
    ttl_seconds: Annotated[int, Field(strict=True, ge=1, le=10**12)]
    half_life_seconds: Annotated[float, Field(gt=0)] | None = None


def clock(ctx):
    return ctx.sql("SELECT clock_timestamp()").scalar_one()


def evaluate(row, now, version=None):
    body = row["body"]
    if body.get("bitemporal"):
        return {"id": row["id"]} | knowledge.as_of(
            body["history"],
            now,
            now,
            body["ttl_seconds"],
            version=version,
            half_life_seconds=body["half_life_seconds"],
        )
    return {"id": row["id"], "version": body["version"]} | knowledge.status(
        datetime.fromisoformat(body["verified_at"]),
        now,
        body["ttl_seconds"],
        invalidated=body["invalidated"],
        source_changed=version is not None and version != body["version"],
        half_life_seconds=body["half_life_seconds"],
    )


@router.post("")
def create(spec: Source, ctx: Tenant) -> Created:
    now = clock(ctx).isoformat()
    return ctx.create(
        "source",
        spec.model_dump(exclude={"valid_from", "valid_until"})
        | {
            "verified_at": now,
            "invalidated": False,
            "bitemporal": bool(spec.bounds(now)),
            "history": [
                {"action": "created", "at": now, "version": spec.version, **spec.bounds(now)}
            ],
        },
    )


def update(row, ctx, action, version, interval):
    body = row["body"]
    now = clock(ctx).isoformat()
    events = body.setdefault(
        "history",
        [
            {
                "action": "legacy_snapshot",
                "at": body["verified_at"],
                "version": body["version"],
                "invalidated": body["invalidated"],
            }
        ],
    )
    bounds = interval.bounds(now)
    if bounds:
        body["bitemporal"] = True
    events.append({"action": action, "at": now, "version": version, **bounds})
    body["invalidated"] = action == "invalidated"
    if not body["invalidated"]:
        body.update(verified_at=now, version=version)
    ctx.save(row, body)


@router.get("/{id}/history")
def history(id: str, ctx: Tenant) -> list[dict[str, Any]]:
    return timeline(ctx.get("source", id)["body"])


def timeline(body):
    return body.get(
        "history",
        [
            {
                "action": "legacy_snapshot",
                "at": body["verified_at"],
                "version": body["version"],
                "invalidated": body["invalidated"],
            }
        ],
    )


@router.get("/{id}/status")
def status(id: str, ctx: Tenant, source_version: Id | None = None) -> dict[str, Any]:
    row = ctx.get("source", id)
    return evaluate(row, clock(ctx), source_version)


@router.post("/{id}/refresh")
def refresh(id: str, spec: Refresh, ctx: Tenant) -> Created:
    row = ctx.get("source", id, lock=True)
    update(row, ctx, "refreshed", spec.version, spec)
    return {"id": id}


@router.post("/{id}/invalidate")
def invalidate(id: str, ctx: Tenant, spec: Interval | None = None) -> Created:
    row = ctx.get("source", id, lock=True)
    update(
        row,
        ctx,
        "invalidated",
        evaluate(row, clock(ctx)).get("version") or row["body"]["version"],
        spec or Interval(),
    )
    return {"id": id}


@router.get("/expired")
def expired(ctx: Tenant) -> list[dict[str, Any]]:
    rows = ctx.list("source", None)
    now = clock(ctx)
    return [result for row in rows if not (result := evaluate(row, now))["usable"]]


@router.get("/{id}/as-of")
def historical(
    id: str,
    ctx: Tenant,
    as_known_at: AwareDatetime,
    valid_at: AwareDatetime,
    source_version: Id | None = None,
) -> dict[str, Any]:
    body = ctx.get("source", id)["body"]
    return {"id": id} | knowledge.as_of(
        timeline(body),
        as_known_at,
        valid_at,
        body["ttl_seconds"],
        version=source_version,
        half_life_seconds=body["half_life_seconds"],
    )
