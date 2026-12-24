"""Signal: a versioned fact feed with persistent consumer cursors, evaluated by Recheck.

Each publication receives a sequence number under the feed's row lock, so a consumer that
resumes after its last acknowledged sequence cannot miss a commit that became visible
later (no timestamp ordering). Delivery is at least once; consumers deduplicate by seq.
Only the assigned publisher can publish. Authority changes are journaled. No push, no
execution permission: Recheck verdicts never authorize an action.
"""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime, ConfigDict, Field, StrictBool

from backend.core import Tenant
from backend.engines import recheck
from backend.modules import signal_journal as journal
from backend.modules import waiting
from backend.modules.assurance import Key
from backend.modules.certification import digest
from backend.modules.pulse import time_us
from backend.schemas import Id, Input

router = APIRouter(prefix="/audit/signal", tags=["Audit"])
KIND = journal.KIND
PAGE = 100


class FeedSpec(Input):
    request_id: Id
    publisher: Key


class FeedReceipt(Input):
    id: str
    registered_at_us: int
    publisher: Key


class Publication(Input):
    model_config = ConfigDict(str_strip_whitespace=False)
    event_id: Id
    fact: Id
    previous_version: Id | None = None
    version: Id
    observed_at: AwareDatetime
    ttl_seconds: Annotated[int, Field(strict=True, ge=1, le=10**12)]
    present: StrictBool
    coverage_complete: StrictBool = False
    invalidated: StrictBool = False


class Authority(Input):
    previous: Key
    publisher: Key


class SignalEvent(Input):
    seq: int
    kind: Literal["fact", "authority"]
    event_id: Id
    received_at_us: int
    publisher: Key
    fact: Id | None = None
    previous_version: Id | None = None
    version: Id | None = None
    observed_at: str | None = None
    ttl_seconds: int | None = None
    present: bool | None = None
    coverage_complete: bool | None = None
    invalidated: bool | None = None
    previous_publisher: Key | None = None


class Changes(Input):
    feed: str
    after: int
    events: list[SignalEvent]
    next: int
    has_more: bool
    cursor: int
    head: int


class Ack(Input):
    cursor: Annotated[int, Field(strict=True, ge=0)]


class Cursor(Input):
    feed: str
    consumer: str
    cursor: int
    head: int


class SignalRecheck(Input):
    claims: dict[Id, recheck.RecheckClaim] = Field(min_length=1, max_length=1024)
    at_seq: Annotated[int, Field(strict=True, ge=0)] | None = None


class SignalRecheckReport(Input):
    feed: str
    seq: int
    evaluated_at: str
    scope: Literal["declared_dependencies_only"]
    facts: dict[Id, str]
    versions: dict[Id, str]
    claims: dict[Id, Literal["supported", "contradicted", "recheck"]]
    affected: list[Id]
    revalidate: list[Id]
    can_execute: Literal[False]


FIELDS = ("version", "observed_at", "ttl_seconds", "present", "coverage_complete", "invalidated")


def facts_at(events, seq):
    """Latest version of each fact among events with sequence <= seq."""
    state = {}
    for event in events:
        if event["seq"] > seq:
            break
        if event["kind"] == "fact":
            state[event["fact"]] = {k: event[k] for k in FIELDS}
    return state


@router.post("/feeds", response_model=FeedReceipt)
def register_feed(spec: FeedSpec, ctx: Tenant) -> dict[str, Any]:
    """Create a feed with one assigned publisher (an observer key of this organization)."""
    ctx.allow("manager")
    ident = digest([KIND, ctx.org, ctx.source, spec.request_id])
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:t,0))", t=KIND + ident)
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id", kind=KIND, id=ident
    ).scalar_one_or_none()
    if previous:
        if previous["spec"] != spec.model_dump():
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return previous["receipt"]
    publisher_ok = ctx.sql(
        """SELECT 1 FROM api_keys WHERE org=:org AND id=:id AND role='observer'
           AND NOT revoked AND 'audit'=ANY(modules)""",
        id=spec.publisher,
    ).first()
    if not publisher_ok:
        raise HTTPException(422, "invalid_publisher")
    receipt = {"id": ident, "registered_at_us": time_us(ctx), "publisher": spec.publisher}
    body = {"spec": spec.model_dump(), "receipt": receipt, "publisher": spec.publisher}
    ctx.create(KIND, body | {"format": 2, "head": 0}, id=ident)
    return receipt


@router.post("/{feed}/observe", response_model=SignalEvent, response_model_exclude_none=True)
def publish(feed: str, spec: Publication, ctx: Tenant) -> dict[str, Any]:
    """Append one fact version. A correction names the version it replaces."""
    ctx.allow("observer")
    row = journal.header(ctx, feed, "update")
    data = row["body"]
    payload = spec.model_dump(mode="json")
    event = journal.event_by_id(ctx, feed, data, spec.event_id)
    if event is not None:
        if any(event.get(k) != v for k, v in payload.items()) or event["kind"] != "fact":
            raise HTTPException(409, "event_id_conflict")
        ctx.replay = True
        return event
    if data["publisher"] != ctx.source:
        raise HTTPException(403, "publisher_not_assigned")
    current = journal.latest_event(ctx, feed, data, spec.fact)
    if (current or {}).get("version") != spec.previous_version:
        raise HTTPException(409, "stale_version")
    if current and current["version"] == spec.version:
        raise HTTPException(409, "version_exists")
    if current is None and journal.fact_count(ctx, feed, data) >= journal.MAX_FACTS:
        raise HTTPException(409, "feed_fact_limit")
    row = journal.normalize(ctx, row)
    record = payload | {
        "seq": journal.head(row["body"]) + 1,
        "kind": "fact",
        "received_at_us": time_us(ctx),
        "publisher": ctx.source,
    }
    journal.append(ctx, row, record)
    return record


@router.post("/{feed}/authority", response_model=SignalEvent, response_model_exclude_none=True)
def change_authority(feed: str, spec: Authority, ctx: Tenant) -> dict[str, Any]:
    """Rotate the publisher. Publications from the previous key are refused afterwards."""
    ctx.allow("manager")
    row = journal.header(ctx, feed, "update")
    data = row["body"]
    if data["publisher"] != spec.previous:
        raise HTTPException(409, "stale_authority")
    if spec.publisher == spec.previous:
        raise HTTPException(422, "same_publisher")
    valid = ctx.sql(
        """SELECT 1 FROM api_keys WHERE org=:org AND id=:id AND role='observer'
           AND NOT revoked AND 'audit'=ANY(modules)""",
        id=spec.publisher,
    ).first()
    if not valid:
        raise HTTPException(422, "invalid_publisher")
    row = journal.normalize(ctx, row)
    seq = journal.head(row["body"]) + 1
    record = {
        "seq": seq,
        "kind": "authority",
        "event_id": f"authority:{seq}",
        "received_at_us": time_us(ctx),
        "publisher": spec.publisher,
        "previous_publisher": spec.previous,
    }
    journal.append(ctx, row, record)
    return record


@router.get("/{feed}/changes", response_model=Changes)
def changes(
    feed: str,
    ctx: Tenant,
    after: Annotated[int, Query(ge=0)] | None = None,
    limit: Annotated[int, Query(ge=1, le=PAGE)] = PAGE,
    wait: Annotated[int, Query(ge=0, le=waiting.MAX_WAIT)] = 0,
) -> dict[str, Any]:
    """Events after `after`, or after this consumer's acknowledged cursor when omitted.

    With `wait`, an empty page waits up to that many seconds for a publication (bounded long
    polling, see backend.modules.waiting); delivery stays at least once, by cursor.
    """
    ctx.allow("manager")
    page = read_changes(ctx, feed, after, limit)
    if wait and not page["events"]:
        latest = [page]

        def published():
            latest[0] = read_changes(ctx, feed, after, limit)
            return bool(latest[0]["events"])

        waiting.until(published, wait)
        page = latest[0]
    return page


def read_changes(ctx, feed, after, limit):
    data = journal.header(ctx, feed)["body"]
    if after is not None and after > journal.MAX_SEQ:
        raise HTTPException(422, "invalid_cursor")
    if journal.modern(data):
        head, cursor, start, page = journal.changes(ctx, feed, after, limit)
    else:
        cursor = data["cursors"].get(ctx.source, 0)
        start = cursor if after is None else after
        head = journal.head(data)
        page = data["events"][start : start + limit]
    if start > head:
        raise HTTPException(422, "invalid_cursor")
    return {
        "feed": feed,
        "after": start,
        "events": page,
        "next": start + len(page),
        "has_more": start + len(page) < head,
        "cursor": cursor,
        "head": head,
    }


@router.post("/{feed}/ack", response_model=Cursor)
def ack(feed: str, spec: Ack, ctx: Tenant) -> dict[str, Any]:
    """Persist this consumer's cursor after it has applied the changes. Never backwards."""
    ctx.allow("manager")
    initial = journal.header(ctx, feed)["body"]
    row = journal.header(ctx, feed, "share" if journal.modern(initial) else "update")
    data = row["body"]
    head = journal.head(data)
    if spec.cursor > head:
        raise HTTPException(422, "invalid_cursor")
    if not journal.modern(data):
        current = data["cursors"].get(ctx.source, 0)
        if spec.cursor < current:
            raise HTTPException(409, "cursor_backwards")
        if spec.cursor == current:
            ctx.replay = True
            return {"feed": feed, "consumer": ctx.source, "cursor": spec.cursor, "head": head}
        journal.normalize(ctx, row)
    journal.acknowledge(ctx, feed, spec.cursor)
    return {"feed": feed, "consumer": ctx.source, "cursor": spec.cursor, "head": head}


@router.get("/{feed}/cursor", response_model=Cursor)
def cursor(feed: str, ctx: Tenant) -> dict[str, Any]:
    ctx.allow("manager")
    data = journal.header(ctx, feed)["body"]
    current, head = journal.cursor(ctx, feed, data)
    return {
        "feed": feed,
        "consumer": ctx.source,
        "cursor": current,
        "head": head,
    }


@router.post("/{feed}/recheck", response_model=SignalRecheckReport)
def recheck_feed(feed: str, spec: SignalRecheck, ctx: Tenant) -> dict[str, Any]:
    """Evaluate claims on the feed's facts as of a sequence, at server time."""
    ctx.allow("manager")
    data = journal.header(ctx, feed)["body"]
    head = journal.head(data)
    seq = head if spec.at_seq is None else spec.at_seq
    if seq > head:
        raise HTTPException(422, "invalid_cursor")
    if journal.modern(data):
        if spec.at_seq is None or seq == head:
            snapshot_head, events = journal.current_snapshot(ctx, feed)
            if spec.at_seq is None:
                seq = snapshot_head
            elif snapshot_head != seq:
                # The caller pinned a sequence that stopped being current between our
                # reads. The immutable journal reconstructs that precise historical state.
                events = journal.history(ctx, feed, seq)
        else:
            events = journal.history(ctx, feed, seq)
    else:
        events = data["events"]
    state = facts_at(events, seq)
    if not state:
        raise HTTPException(409, "no_facts")
    try:
        model = recheck.RecheckInput.model_validate(
            {"facts": state, "claims": spec.model_dump(mode="json")["claims"]}
        )
    except ValueError as exc:
        raise HTTPException(422, "invalid_claims") from exc
    now: datetime = ctx.sql("SELECT clock_timestamp()").scalar_one()
    return recheck.evaluate(model, now) | {
        "feed": feed,
        "seq": seq,
        "evaluated_at": now.isoformat(),
        "versions": {k: v["version"] for k, v in sorted(state.items())},
    }
