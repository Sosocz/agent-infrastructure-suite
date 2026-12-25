"""Tenant-local coordination. A lease authorizes a submission, never an external effect.

Team extensions (D-15, additive): addressed messages with a server-side read cursor (inbox),
stated presence next to observed activity, exclusive resource reservations (for example file
paths) with leases and fencing, and voluntary release of a task lease for a hand-off.
"""

import json
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import AfterValidator, Field

from backend.canonical import ascii_digest
from backend.core import Tenant
from backend.modules import waiting
from backend.schemas import Digest, Input

router = APIRouter(prefix="/sync", tags=["Sync"])
Key = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,96}$")]
Number = Annotated[int, Field(strict=True, ge=1, le=2**53 - 1)]
Duration = Annotated[int, Field(strict=True, ge=1, le=3600)]


class Command(Input):
    request_id: Name


class Workspace(Command):
    op: Literal["create_workspace"]
    members: list[Key] = Field(max_length=256)
    # Optional public names, resolved by GET /v1/sync/{workspace}/resolve/{name}.
    agent_names: dict[Name, Key] | None = Field(default=None, max_length=256)


class Member(Command):
    workspace: Key


class Names(Member):
    """Replace the public names of a workspace, all at once, against the revision last read."""

    op: Literal["set_agent_names"]
    directory_revision: Annotated[int, Field(strict=True, ge=1, le=2**53 - 1)]
    agent_names: dict[Name, Key] = Field(max_length=256)


class Message(Member):
    op: Literal["send_message"]
    text: str = Field(min_length=1, max_length=2048, pattern=r"^[^\x00]+$")
    # Optional addressing. A direct message is visible to its sender and recipient only.
    to: Key | None = None
    kind: Literal["note", "review_request", "handoff", "alert"] = "note"
    task: Name | None = None


class Ack(Member):
    """Advance the caller's read cursor. Cursors never move backwards."""

    op: Literal["ack"]
    seq: Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]


class Presence(Member):
    """A stated availability. Readers also see observed activity; neither is a guarantee."""

    op: Literal["presence"]
    status: Literal["active", "busy", "limited", "offline"]
    note: str | None = Field(None, max_length=280, pattern=r"^[^\x00]+$")


def normalized(name):
    # A reservation name is a label, never opened as a file, but keep one spelling per path.
    if any(part in ("", ".", "..") for part in name.split("/")):
        raise ValueError("non_normalized_resource")
    return name


Path = Annotated[
    str,
    Field(pattern=r"^[A-Za-z0-9_@+:=,.-][A-Za-z0-9_@+:=,./-]{0,255}$"),
    AfterValidator(normalized),
]


class Reserve(Member):
    """All-or-nothing exclusive leases on named resources, e.g. repository paths."""

    epochs: dict[Path, Number] | None = Field(default=None, max_length=64)
    op: Literal["reserve"]
    resources: list[Path] = Field(min_length=1, max_length=64)
    lease_seconds: Duration = 600
    purpose: str | None = Field(None, max_length=280, pattern=r"^[^\x00]+$")


class Release(Member):
    # Missing only for replay of pre-fencing receipts.
    epochs: dict[Path, Number] | None = Field(default=None, max_length=64)
    op: Literal["release"]
    resources: list[Path] = Field(min_length=1, max_length=64)


class Task(Member):
    task: Name


class Add(Task):
    op: Literal["add_task"]
    input_sha256: Digest
    dependencies: list[Name] = Field(default_factory=list, max_length=32)


class Versioned(Task):
    revision: Number


class Revise(Versioned):
    op: Literal["revise_task"]
    input_sha256: Digest


class Claim(Versioned):
    op: Literal["claim_task"]
    lease_seconds: Duration = 60


class Fenced(Versioned):
    epoch: Number


class Heartbeat(Fenced):
    op: Literal["heartbeat"]
    lease_seconds: Duration = 60


class Submit(Fenced):
    op: Literal["submit_result"]
    result_sha256: Digest


class RequestReview(Fenced):
    op: Literal["request_review"]


class Review(Fenced):
    op: Literal["review"]
    result_sha256: Digest
    verdict: Literal["approve", "reject"]


class ReleaseTask(Fenced):
    """The owner gives a leased task back, e.g. before a usage limit. The next claim fences it."""

    op: Literal["release_task"]


Mutation = Annotated[
    Workspace
    | Names
    | Message
    | Add
    | Revise
    | Claim
    | Heartbeat
    | Submit
    | RequestReview
    | Review
    | ReleaseTask
    | Ack
    | Presence
    | Reserve
    | Release,
    Field(discriminator="op"),
]


def member(ctx, workspace, *, lock=False):
    row = ctx.get("sync_workspace", workspace, lock=lock)
    if ctx.source not in row["body"]["members"]:
        raise HTTPException(404, "not_found")
    return row["body"]["members"]


def upsert(ctx, kind, id, initial):
    """Create the row if absent, then return it locked. Concurrent creators wait on the key."""
    ctx.sql(
        """INSERT INTO resources(org,kind,id,body) VALUES (:org,:kind,:id,cast(:body AS jsonb))
           ON CONFLICT DO NOTHING""",
        kind=kind,
        id=id,
        body=json.dumps(initial),
    )
    return ctx.get(kind, id, lock=True)


def resource_id(workspace, name):
    return workspace + "." + sha256(name.encode()).hexdigest()[:32]


def lock_reservations(ctx, workspace, names, *, create):
    """Lock in caller's sorted label order, independent of DB collation."""
    ids = [resource_id(workspace, name) for name in names]
    if create:
        initial = [
            {
                "id": key,
                "body": {
                    "workspace": workspace,
                    "resource": name,
                    "owner": None,
                    "epoch": 0,
                    "expires_at": None,
                },
            }
            for key, name in zip(ids, names, strict=True)
        ]
        ctx.sql(
            """INSERT INTO resources(org,kind,id,body)
               SELECT :org,'sync_reservation',entry->>'id',entry->'body'
               FROM jsonb_array_elements(cast(:rows AS jsonb)) WITH ORDINALITY AS t(entry,pos)
               ORDER BY pos ON CONFLICT DO NOTHING""",
            rows=json.dumps(initial),
        )
    rows = (
        ctx.sql(
            """SELECT id,body,version FROM resources
           WHERE org=:org AND kind='sync_reservation' AND id=ANY(cast(:ids AS text[]))
           ORDER BY array_position(cast(:ids AS text[]),id) FOR UPDATE""",
            ids=ids,
        )
        .mappings()
        .all()
    )
    if [row["body"]["resource"] for row in rows] != names:
        raise HTTPException(404, "not_found")
    return rows


def reserve(ctx, cmd):
    ctx.allow("manager", "agent")
    names = sorted(set(cmd.resources))
    epochs = cmd.epochs or {}
    if not epochs.keys() <= set(names):
        raise HTTPException(409, "reservation_lost")
    rows = lock_reservations(ctx, cmd.workspace, names, create=True)
    # Waiting for the last row can outlive an earlier lease. Decide ownership
    # at a single DB instant only after all rows are exclusively locked.
    clock = now(ctx)
    until = (clock + timedelta(seconds=cmd.lease_seconds)).isoformat()
    held = []
    for row in rows:
        state = row["body"]
        live = state["expires_at"] and datetime.fromisoformat(state["expires_at"]) > clock
        if live and state["owner"] != ctx.source:
            raise HTTPException(409, "reserved")
        expected = epochs.get(state["resource"])
        if (live and expected != state["epoch"]) or (not live and expected is not None):
            raise HTTPException(409, "reservation_lost")
        # An unbroken hold keeps its first epoch: what was created under it is still covered after a renewal.
        first = state.get("first_epoch", state["epoch"]) if live else state["epoch"] + 1
        state.update(owner=ctx.source, epoch=state["epoch"] + 1, first_epoch=first)
        state.update(expires_at=until, purpose=cmd.purpose)
        held.append({"resource": state["resource"], "epoch": state["epoch"]})
    updates = [
        {
            "id": row["id"],
            "version": row["version"],
            "body": row["body"],
            "expected": epochs.get(row["body"]["resource"]),
        }
        for row in rows
    ]
    changed = ctx.sql(
        """UPDATE resources AS r SET body=u.body, version=r.version+1
           FROM jsonb_to_recordset(cast(:updates AS jsonb))
             AS u(id text,version int,body jsonb,expected bigint)
           WHERE r.org=:org AND r.kind='sync_reservation' AND r.id=u.id AND r.version=u.version
             AND (u.expected IS NULL OR (r.body->>'owner'=:source
               AND (r.body->>'epoch')::bigint=u.expected
               AND (r.body->>'expires_at')::timestamptz>clock_timestamp()))""",
        updates=json.dumps(updates),
    )
    if changed.rowcount != len(rows):
        raise HTTPException(409, "reservation_lost")
    return {"workspace": cmd.workspace, "owner": ctx.source, "expires_at": until, "held": held}


def release(ctx, cmd):
    ctx.allow("manager", "agent")
    names = sorted(set(cmd.resources))
    if not cmd.epochs or set(names) != set(cmd.epochs) or len(names) != len(cmd.resources):
        raise HTTPException(409, "reservation_epochs_required")
    rows = lock_reservations(ctx, cmd.workspace, names, create=False)
    clock = now(ctx)
    for name, row in zip(names, rows, strict=True):
        state = row["body"]
        if (
            state["owner"] != ctx.source
            or state["epoch"] != cmd.epochs[name]
            or not state["expires_at"]
            or datetime.fromisoformat(state["expires_at"]) <= clock
        ):
            raise HTTPException(409, "reservation_lost")
    releases = [
        {"id": row["id"], "version": row["version"], "epoch": cmd.epochs[name]}
        for name, row in zip(names, rows, strict=True)
    ]
    changed = ctx.sql(
        """UPDATE resources AS r SET body=jsonb_set(r.body,'{expires_at}','null'::jsonb),
            version=r.version+1 FROM jsonb_to_recordset(cast(:releases AS jsonb))
            AS u(id text,version int,epoch bigint)
            WHERE r.org=:org AND r.kind='sync_reservation' AND r.id=u.id AND r.version=u.version
            AND r.body->>'owner'=:source AND (r.body->>'epoch')::bigint=u.epoch
            AND (r.body->>'expires_at')::timestamptz>clock_timestamp()""",
        releases=json.dumps(releases),
    )
    if changed.rowcount != len(rows):
        raise HTTPException(409, "reservation_lost")
    return {"workspace": cmd.workspace, "released": names, "epochs": cmd.epochs}


def last_seq(ctx, workspace):
    return ctx.sql(
        """SELECT coalesce(max(seq),0) FROM sync_events
           WHERE org=:org AND workspace=:workspace AND op='send_message'""",
        workspace=workspace,
    ).scalar_one()


def create(ctx, cmd):
    ctx.allow("manager")
    members = sorted(set(cmd.members) | {ctx.source})
    count = ctx.sql(
        """SELECT count(*) FROM api_keys WHERE org=:org AND id=ANY(:ids)
                    AND NOT revoked AND 'sync'=ANY(modules) AND role<>'observer'""",
        ids=members,
    ).scalar_one()
    if count != len(members):
        raise HTTPException(422, "invalid_workspace_member")
    body = {"members": members}
    if cmd.agent_names:
        if not set(cmd.agent_names.values()) <= set(members):
            raise HTTPException(422, "named_agent_not_member")
        body["agent_names"] = cmd.agent_names
    return {"workspace": ctx.create("sync_workspace", body)["id"], **body}


def rename(ctx, cmd):
    ctx.allow("manager")
    row = ctx.get("sync_workspace", cmd.workspace, lock=True)
    body = row["body"]
    if ctx.source not in body["members"]:
        raise HTTPException(404, "not_found")
    if row["version"] != cmd.directory_revision:
        raise HTTPException(409, "stale_version")
    if not set(cmd.agent_names.values()) <= set(body["members"]):
        raise HTTPException(422, "named_agent_not_member")
    ctx.save(row, body | {"agent_names": cmd.agent_names})
    return {
        "workspace": cmd.workspace,
        "agent_names": cmd.agent_names,
        "directory_revision": row["version"] + 1,
    }


def task_row(ctx, workspace, task, *, lock=False):
    return ctx.get("sync_task", workspace + "." + task, lock=lock)


def assert_live(ctx, row, state, cmd):
    if state["state"] != "leased" or state["owner"] != ctx.source:
        raise HTTPException(409, "lease_lost")
    # The row lock was acquired before reading the wall clock. Recheck expiry inside
    # the UPDATE so an expired lease cannot be renewed while waiting for a lock.
    if isinstance(cmd, Heartbeat):
        state["expires_at"] = expiry(ctx, cmd.lease_seconds)
    else:
        state.update(state="submitted", result_sha256=cmd.result_sha256, expires_at=None)
    changed = ctx.sql(
        """UPDATE resources SET body=cast(:data AS jsonb), version=version+1
        WHERE org=:org AND kind='sync_task' AND id=:id AND version=:version
            AND body->>'owner'=:source AND body->>'state'='leased'
            AND (body->>'epoch')::bigint=:epoch AND (body->>'revision')::bigint=:revision
            AND (body->>'expires_at')::timestamptz>clock_timestamp()""",
        data=json.dumps(state),
        id=row["id"],
        version=row["version"],
        epoch=cmd.epoch,
        revision=cmd.revision,
    )
    if not changed.rowcount:
        raise HTTPException(409, "lease_lost")


def now(ctx):
    return ctx.sql("SELECT clock_timestamp()").scalar_one()


def expiry(ctx, seconds):
    return (now(ctx) + timedelta(seconds=seconds)).isoformat()


def transition(ctx, cmd):
    if isinstance(cmd, Workspace):
        return create(ctx, cmd)
    if isinstance(cmd, Names):
        return rename(ctx, cmd)
    # Serialize message sequence allocation per workspace so a cursor cannot skip
    # an earlier still-uncommitted message. Tasks lock only their own rows.
    members = member(ctx, cmd.workspace, lock=isinstance(cmd, Message))
    if isinstance(cmd, Message):
        ctx.allow("manager", "agent", "reviewer")
        if cmd.to is not None and (
            cmd.to not in members
            or not ctx.sql(
                "SELECT 1 FROM api_keys WHERE org=:org AND id=:recipient AND NOT revoked",
                recipient=cmd.to,
            ).first()
        ):
            raise HTTPException(422, "recipient_not_member")
        out = {"workspace": cmd.workspace, "text": cmd.text, "sender": ctx.source}
        extra = {"to": cmd.to, "kind": cmd.kind, "task": cmd.task}
        # Keep the historical receipt shape for plain broadcast notes.
        return out | {k: v for k, v in extra.items() if v is not None and v != "note"}
    if isinstance(cmd, Ack):
        if cmd.seq > last_seq(ctx, cmd.workspace):
            raise HTTPException(422, "cursor_ahead")
        row = upsert(ctx, "sync_cursor", cmd.workspace + "." + ctx.source, {"seq": 0})
        state = row["body"]
        if cmd.seq > state["seq"]:
            state["seq"] = cmd.seq
            ctx.save(row, state)
        return {"workspace": cmd.workspace, "seq": state["seq"]}
    if isinstance(cmd, Presence):
        row = upsert(ctx, "sync_presence", cmd.workspace + "." + ctx.source, {})
        state = {"status": cmd.status, "note": cmd.note, "stated_at": now(ctx).isoformat()}
        ctx.save(row, state)
        return {"workspace": cmd.workspace, "member": ctx.source} | state
    if isinstance(cmd, Reserve):
        return reserve(ctx, cmd)
    if isinstance(cmd, Release):
        return release(ctx, cmd)
    if isinstance(cmd, (Add, Revise)):
        ctx.allow("manager")
    elif isinstance(cmd, Review):
        ctx.allow("reviewer")
    else:
        ctx.allow("agent")
    if isinstance(cmd, Add):
        # Only existing, immutable edges to older tasks. No cycles or deletions.
        for parent in set(cmd.dependencies):
            task_row(ctx, cmd.workspace, parent)
        state = {
            "workspace": cmd.workspace,
            "task": cmd.task,
            "revision": 1,
            "epoch": 0,
            "state": "ready",
            "input_sha256": cmd.input_sha256,
            "owner": None,
            "expires_at": None,
            "dependencies": sorted(set(cmd.dependencies)),
        }
        ctx.create("sync_task", state, id=cmd.workspace + "." + cmd.task)
        return state
    row = task_row(ctx, cmd.workspace, cmd.task, lock=True)
    state = row["body"]
    if cmd.revision != state["revision"] or isinstance(cmd, Fenced) and cmd.epoch != state["epoch"]:
        raise HTTPException(409, "stale_version")
    if state["state"] == "reviewed":
        raise HTTPException(409, "review_final")
    if isinstance(cmd, Revise):
        state.update(
            revision=cmd.revision + 1,
            input_sha256=cmd.input_sha256,
            state="ready",
            owner=None,
            expires_at=None,
            result_sha256=None,
            reviewer=None,
        )
    elif isinstance(cmd, Claim):
        if state["state"] != "ready" and not (
            state["state"] == "leased" and datetime.fromisoformat(state["expires_at"]) <= now(ctx)
        ):
            raise HTTPException(409, "not_available")
        for parent in state["dependencies"]:
            if task_row(ctx, cmd.workspace, parent)["body"]["state"] != "reviewed":
                raise HTTPException(409, "dependency_pending")
        state.update(
            state="leased",
            owner=ctx.source,
            epoch=state["epoch"] + 1,
            expires_at=expiry(ctx, cmd.lease_seconds),
        )
    elif isinstance(cmd, (Heartbeat, Submit)):
        assert_live(ctx, row, state, cmd)
        return state
    elif isinstance(cmd, ReleaseTask):
        # An expired lease can still be returned by its last owner; nobody else may.
        if state["state"] != "leased" or state["owner"] != ctx.source:
            raise HTTPException(409, "lease_lost")
        state.update(state="ready", owner=None, expires_at=None)
    elif isinstance(cmd, RequestReview):
        if state["state"] != "submitted" or state["owner"] != ctx.source:
            raise HTTPException(409, "submission_required")
        state.update(state="in_review")
    elif isinstance(cmd, Review):
        if state["state"] != "in_review" or cmd.result_sha256 != state["result_sha256"]:
            raise HTTPException(409, "review_mismatch")
        if ctx.sql(
            """SELECT 1 FROM api_keys a JOIN api_keys b ON a.org=b.org
            WHERE a.org=:org AND a.id=:source AND b.id=:owner
              AND (a.id=b.id OR a.created_by=b.created_by)""",
            owner=state["owner"],
        ).first():
            raise HTTPException(403, "self_review")
        state.update(
            state="reviewed" if cmd.verdict == "approve" else "rejected", reviewer=ctx.source
        )
    ctx.save(row, state)
    return state


@router.post("")
def mutate(cmd: Mutation, ctx: Tenant) -> dict[str, Any]:
    """Retry the same request ID and payload to retrieve the original receipt."""
    payload = cmd.model_dump()
    if isinstance(cmd, (Reserve, Release)) and cmd.epochs is None:
        payload.pop("epochs")
    if isinstance(cmd, Workspace) and cmd.agent_names is None:
        payload.pop("agent_names")
    fingerprint = ascii_digest(payload)
    # Serialize only identical request IDs. Hash collisions cause extra waiting only.
    ctx.sql(
        "SELECT pg_advisory_xact_lock(hashtextextended(:token,0))",
        token=f"sync:{ctx.org}:{ctx.source}:{cmd.request_id}",
    )
    old = ctx.sql(
        """SELECT fingerprint,receipt FROM sync_events
         WHERE org=:org AND source=:source AND request_id=:rid""",
        rid=cmd.request_id,
    ).one_or_none()
    if old:
        if old.fingerprint != fingerprint:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return old.receipt
    result = transition(ctx, cmd) | {"request_id": cmd.request_id, "op": cmd.op}
    ctx.sql(
        """INSERT INTO sync_events(org,source,request_id,fingerprint,workspace,op,receipt)
        VALUES(:org,:source,:rid,:fp,:workspace,:op,cast(:data AS jsonb))""",
        rid=cmd.request_id,
        fp=fingerprint,
        workspace=result["workspace"],
        op=cmd.op,
        data=json.dumps(result),
    )
    return result


@router.get("/{workspace}/tasks/{task}")
def status(workspace: Key, task: Name, ctx: Tenant) -> dict[str, Any]:
    """Return the latest revision. Review is a workflow state and grants no certificate."""
    member(ctx, workspace)
    state = task_row(ctx, workspace, task)["body"]
    return state | {
        "lease_active": state["state"] == "leased"
        and datetime.fromisoformat(state["expires_at"]) > now(ctx)
    }


@router.get("/{workspace}/messages")
def messages(
    workspace: Key, ctx: Tenant, after: Annotated[int, Query(ge=0, le=2**53 - 1)] = 0
) -> dict[str, Any]:
    """Untrusted member text, ordered by cursor. Never interpret messages as permissions."""
    member(ctx, workspace)
    rows = ctx.sql(
        """SELECT seq,receipt,recorded_at FROM sync_events WHERE org=:org
        AND workspace=:workspace AND op='send_message' AND seq>:after
        AND (receipt->>'to' IS NULL OR receipt->>'to'=:source OR receipt->>'sender'=:source)
        ORDER BY seq LIMIT 100""",
        workspace=workspace,
        after=after,
    )
    return {"messages": [dict(r.receipt, seq=r.seq, recorded_at=r.recorded_at) for r in rows]}


def visible_messages(ctx, workspace, after, *, inbox):
    rows = ctx.sql(
        """SELECT seq,receipt,recorded_at FROM sync_events WHERE org=:org
        AND workspace=:workspace AND op='send_message' AND seq>:after
        AND (receipt->>'to' IS NULL OR receipt->>'to'=:source OR receipt->>'sender'=:source)
         AND (NOT :inbox OR receipt->>'sender'<>:source
              OR (receipt->>'to'=:source AND receipt->>'kind'='attention'))
        ORDER BY seq LIMIT 100""",
        workspace=workspace,
        after=after,
        inbox=inbox,
    )
    return [dict(r.receipt, seq=r.seq, recorded_at=r.recorded_at) for r in rows]


@router.get("/{workspace}/inbox")
def inbox(
    workspace: Key,
    ctx: Tenant,
    wait: Annotated[int, Query(ge=0, le=waiting.MAX_WAIT)] = 0,
) -> dict[str, Any]:
    """Unread messages for the caller (direct or broadcast, not its own) after its server cursor.

    Reading does not acknowledge: call op=ack with the last handled seq, so a crash between
    reading and handling loses nothing. With `wait`, an empty inbox waits up to that many seconds
    for a message (bounded long polling, see backend.modules.waiting).
    """
    member(ctx, workspace)
    if wait:
        waiting.until(lambda: unread_count(ctx, workspace, read_cursor(ctx, workspace)) > 0, wait)
    cursor = read_cursor(ctx, workspace)
    return {
        "cursor": cursor,
        "unread": unread_count(ctx, workspace, cursor),
        "messages": visible_messages(ctx, workspace, cursor, inbox=True),
    }


def read_cursor(ctx, workspace):
    return (
        ctx.sql(
            """SELECT (body->>'seq')::bigint FROM resources
           WHERE org=:org AND kind='sync_cursor' AND id=:id""",
            id=workspace + "." + ctx.source,
        ).scalar_one_or_none()
        or 0
    )


def unread_count(ctx, workspace, cursor):
    return ctx.sql(
        """SELECT count(*) FROM sync_events WHERE org=:org AND workspace=:workspace
        AND op='send_message' AND seq>:after
        AND (receipt->>'sender'<>:source OR (receipt->>'to'=:source AND receipt->>'kind'='attention'))
        AND (receipt->>'to' IS NULL OR receipt->>'to'=:source)""",
        workspace=workspace,
        after=cursor,
    ).scalar_one()


@router.get("/{workspace}/members")
def members(workspace: Key, ctx: Tenant) -> dict[str, Any]:
    """Stated presence and last observed activity. Neither proves that a member is working."""
    directory = ctx.get("sync_workspace", workspace)
    ids = directory["body"]["members"]
    if ctx.source not in ids:
        raise HTTPException(404, "not_found")
    live = set(
        ctx.sql(
            "SELECT id FROM api_keys WHERE org=:org AND id=ANY(:ids) AND NOT revoked", ids=ids
        ).scalars()
    )
    aliases = {
        name: kid for name, kid in directory["body"].get("agent_names", {}).items() if kid in live
    }
    stated = {
        r.id.rsplit(".", 1)[1]: r.body
        for r in ctx.sql(
            """SELECT id,body FROM resources WHERE org=:org AND kind='sync_presence'
               AND id LIKE :prefix""",
            prefix=workspace + ".%",
        )
    }
    seen = {
        r.source: r.at
        for r in ctx.sql(
            """SELECT source,max(recorded_at) AS at FROM sync_events
               WHERE org=:org AND workspace=:workspace GROUP BY source""",
            workspace=workspace,
        )
    }
    return {
        "observed_at": now(ctx),
        "you": ctx.source,
        "directory_revision": directory["version"],
        "agent_names": aliases,
        "members": [
            {
                "member": m,
                "active": m in live,
                "stated": stated.get(m),
                "last_activity": seen.get(m),
            }
            for m in ids
        ],
    }


@router.get("/{workspace}/tasks")
def tasks(workspace: Key, ctx: Tenant) -> dict[str, Any]:
    """Every task of the workspace with its current revision and lease."""
    member(ctx, workspace)
    clock = now(ctx)
    rows = ctx.sql(
        """SELECT body FROM resources WHERE org=:org AND kind='sync_task'
           AND body->>'workspace'=:workspace ORDER BY id LIMIT 1000""",
        workspace=workspace,
    ).scalars()
    return {
        "tasks": [
            b
            | {
                "lease_active": b["state"] == "leased"
                and datetime.fromisoformat(b["expires_at"]) > clock
            }
            for b in rows
        ]
    }


@router.get("/{workspace}/reservations")
def reservations(workspace: Key, ctx: Tenant) -> dict[str, Any]:
    """Live reservations only. An expired reservation can be taken by anyone."""
    member(ctx, workspace)
    rows = ctx.sql(
        """SELECT body FROM resources WHERE org=:org AND kind='sync_reservation'
           AND body->>'workspace'=:workspace AND (body->>'expires_at')::timestamptz>clock_timestamp()
           ORDER BY body->>'resource' LIMIT 1001""",
        workspace=workspace,
    ).scalars()
    live = list(rows)
    return {"reservations": live[:1000], "truncated": len(live) > 1000}
