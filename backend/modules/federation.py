"""One node's verified copy of trusted knowledge logs.

Publishing one's own entry and importing a peer's are the same operation with the same checks,
so a node needs no trust in the relay that delivered an entry. Heads are exchanged to find
missing entries and to compare histories. Evidence of equivocation is kept and is final.
"""

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field

from backend.core import Tenant
from backend.engines import federation as engine
from backend.modules.pulse import time_us
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/knowledge/federation", tags=["Knowledge Expiration"])
BATCH = 100
MAX_ANCESTORS = 1024
MAX_STATEMENTS = 256
CLOCK_SKEW_US = 300 * 1_000_000


class Trust(Input):
    public_key: Digest
    namespaces: list[Id] = Field(min_length=1, max_length=32)
    # Longest silence after which the issuer's statements stop being usable. It bounds how long
    # a node cut from the network, or fed by a peer that withholds entries, misses a retraction.
    max_silence_seconds: Annotated[int, Field(strict=True, ge=1, le=366 * 86400)]


class State(Input):
    issuer: Digest
    state: Literal["active", "suspended"]


class Batch(Input):
    entries: list[dict[str, Any]] = Field(min_length=1, max_length=BATCH)


def issuer_view(row):
    return {
        "issuer": row["issuer"],
        "state": row["state"],
        "head_seq": row["head_seq"],
        "head_hash": row["head_hash"],
        "head_at_us": row["head_at_us"],
        **row["policy"],
    }


def find(ctx, issuer, lock=False):
    row = (
        ctx.sql(
            "SELECT * FROM fed_issuers WHERE org=:org AND issuer=:i"
            + (" FOR UPDATE" if lock else ""),
            i=issuer,
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "issuer_not_trusted")
    return dict(row)


@router.post("/issuers")
def trust(spec: Trust, ctx: Tenant) -> dict[str, Any]:
    """Trust a public key for subject prefixes. Calling again replaces the policy."""
    ctx.allow("manager")
    try:
        engine.signing_key(spec.public_key)
    except ValueError as exc:
        raise HTTPException(422, "invalid_key") from exc
    policy = {
        "namespaces": sorted(set(spec.namespaces)),
        "max_silence_seconds": spec.max_silence_seconds,
    }
    ident = engine.issuer_id(spec.public_key)
    ctx.sql(
        """INSERT INTO fed_issuers(org,issuer,root_key,active_key,policy,state,head_seq)
           VALUES(:org,:i,:key,:key,cast(:policy AS jsonb),'active',0)
           ON CONFLICT(org,issuer) DO UPDATE SET policy=EXCLUDED.policy""",
        i=ident,
        key=spec.public_key,
        policy=json.dumps(policy),
    )
    return issuer_view(find(ctx, ident)) | {"can_execute": False}


@router.post("/issuers/state")
def set_state(spec: State, ctx: Tenant) -> dict[str, Any]:
    """Suspend or resume an issuer. Proven equivocation cannot be cleared: trust a new key."""
    ctx.allow("manager")
    row = find(ctx, spec.issuer, lock=True)
    if row["state"] == "equivocated":
        raise HTTPException(409, "issuer_equivocated")
    ctx.sql(
        "UPDATE fed_issuers SET state=:state WHERE org=:org AND issuer=:i",
        i=spec.issuer,
        state=spec.state,
    )
    return issuer_view(row | {"state": spec.state}) | {"can_execute": False}


@router.get("/heads")
def heads(ctx: Tenant) -> dict[str, Any]:
    """Position of each trusted log on this node."""
    ctx.allow("manager", "reader")
    rows = ctx.sql("SELECT * FROM fed_issuers WHERE org=:org ORDER BY issuer").mappings()
    return {"heads": [issuer_view(r) for r in rows], "can_execute": False}


@router.get("/entries")
def entries(
    issuer: Digest,
    ctx: Tenant,
    after: Annotated[int, Query(ge=0, le=2**53 - 1)] = 0,
    limit: Annotated[int, Query(ge=1, le=BATCH)] = BATCH,
) -> dict[str, Any]:
    """Signed entries in log order, for peers and offline verification."""
    ctx.allow("manager", "reader")
    row = find(ctx, issuer)
    page = list(
        ctx.sql(
            """SELECT entry FROM fed_entries WHERE org=:org AND issuer=:i AND seq>:after
               ORDER BY seq LIMIT :n""",
            i=issuer,
            after=after,
            n=limit + 1,
        ).scalars()
    )
    forks = list(
        ctx.sql(
            "SELECT entry FROM fed_forks WHERE org=:org AND issuer=:i ORDER BY seq,hash LIMIT 8",
            i=issuer,
        ).scalars()
    )
    return {
        "issuer": issuer,
        "root_key": row["root_key"],
        "entries": page[:limit],
        "has_more": len(page) > limit,
        "fork_evidence": forks,
        "can_execute": False,
    }


@router.post("/entries")
def append(spec: Batch, ctx: Tenant) -> dict[str, Any]:
    """Verify and store consecutive entries of one trusted log. Stops at the first refusal."""
    ctx.allow("manager")
    issuers = {str(e.get("issuer")) for e in spec.entries}
    if len(issuers) != 1:
        raise HTTPException(422, "one_issuer_per_batch")
    issuer = issuers.pop()
    if not engine.HEX.match(issuer):
        raise HTTPException(422, "invalid_entry")
    row = find(ctx, issuer, lock=True)
    if row["state"] == "suspended":
        raise HTTPException(409, "issuer_suspended")
    now = time_us(ctx)
    rotations = [
        tuple(r)
        for r in ctx.sql(
            """SELECT seq,entry->'body'->>'new_key' FROM fed_entries
               WHERE org=:org AND issuer=:i AND type='rotate' ORDER BY seq""",
            i=issuer,
        )
    ]
    known = dict(
        ctx.sql(
            "SELECT seq,hash FROM fed_entries WHERE org=:org AND issuer=:i AND seq=ANY(:s)",
            i=issuer,
            s=[
                e["seq"]
                for e in spec.entries
                if type(e.get("seq")) is int and 0 < e["seq"] <= row["head_seq"]
            ],
        ).all()
    )
    head_seq, head_hash, head_at = row["head_seq"], row["head_hash"], row["head_at_us"]
    stored, duplicates, rejected, fork = [], 0, None, None
    for entry in spec.entries:
        if row["state"] == "equivocated":
            rejected = "issuer_equivocated"
            break
        try:
            seq = entry.get("seq")
            if type(seq) is not int or seq > head_seq + 1:
                rejected = "gap"
                break
            key = engine.verify_entry(entry, engine.key_at(row["root_key"], rotations, seq))
        except engine.InvalidEntry as exc:
            rejected = str(exc)
            break
        if seq <= head_seq:
            if known[seq] == key:
                duplicates += 1
                continue
            fork = (seq, key, entry)
            break
        if entry["prev"] != (head_hash or engine.GENESIS):
            fork = (seq, key, entry)
            break
        if entry["at_us"] > now + CLOCK_SKEW_US or entry["at_us"] < (head_at or 0):
            rejected = "invalid_time"
            break
        body = entry["body"]
        stored.append(
            {
                "seq": seq,
                "hash": key,
                "type": body["type"],
                "subject": body.get("subject"),
                "target": body.get("target"),
                "at_us": entry["at_us"],
                "entry": entry,
            }
        )
        known[seq] = key
        head_seq, head_hash, head_at = seq, key, entry["at_us"]
        if body["type"] == "rotate":
            rotations.append((seq, body["new_key"]))
    if stored:
        ctx.sql(
            """INSERT INTO fed_entries(org,issuer,seq,hash,type,subject,target,at_us,received_us,entry)
               SELECT :org,:i,seq,hash,type,subject,target,at_us,:now,entry
               FROM jsonb_to_recordset(cast(:rows AS jsonb))
                 AS t(seq bigint,hash text,type text,subject text,target text,at_us bigint,entry jsonb)""",
            i=issuer,
            now=now,
            rows=json.dumps(stored),
        )
    state = row["state"]
    if fork:
        seq, key, entry = fork
        ctx.sql(
            """INSERT INTO fed_forks(org,issuer,hash,seq,entry,detected_us)
               VALUES(:org,:i,:hash,:seq,cast(:entry AS jsonb),:now) ON CONFLICT DO NOTHING""",
            i=issuer,
            hash=key,
            seq=seq,
            entry=json.dumps(entry),
            now=now,
        )
        state, rejected = "equivocated", "issuer_equivocated"
    if stored or fork:
        ctx.sql(
            """UPDATE fed_issuers SET state=:state,head_seq=:seq,head_hash=:hash,head_at_us=:at,
                 active_key=:key WHERE org=:org AND issuer=:i""",
            i=issuer,
            state=state,
            seq=head_seq,
            hash=head_hash,
            at=head_at,
            key=engine.key_at(row["root_key"], rotations, head_seq + 1),
        )
    return {
        "issuer": issuer,
        "state": state,
        "accepted": len(stored),
        "duplicates": duplicates,
        "rejected": rejected,
        "head_seq": head_seq,
        "head_hash": head_hash,
        "can_execute": False,
    }


@router.get("/resolve")
def resolve(subject: Id, ctx: Tenant) -> dict[str, Any]:
    """What the trusted issuers currently say about a subject, with conflicts and origins."""
    ctx.allow("manager", "reader")
    # Shared locks taken first: every later query then reads the same logs.
    trusted = {
        r["issuer"]: r
        for r in ctx.sql(
            """SELECT issuer,state,policy,head_at_us FROM fed_issuers
               WHERE org=:org ORDER BY issuer FOR SHARE"""
        ).mappings()
    }
    found = {
        r.hash: r.entry
        for r in ctx.sql(
            """SELECT DISTINCT ON (issuer) hash,entry FROM fed_entries
               WHERE org=:org AND subject=:subject ORDER BY issuer,seq DESC LIMIT :n""",
            subject=subject,
            n=MAX_STATEMENTS + 1,
        )
    }
    if len(found) > MAX_STATEMENTS:
        raise HTTPException(422, "too_many_statements")
    entries, frontier = dict(found), found
    while frontier:
        wanted = {p for e in frontier.values() for p in e["body"]["derived_from"]} - entries.keys()
        if len(entries) + len(wanted) > MAX_ANCESTORS:
            raise HTTPException(422, "too_many_ancestors")
        frontier = {
            r.hash: r.entry
            for r in ctx.sql(
                """SELECT hash,entry FROM fed_entries
                   WHERE org=:org AND hash=ANY(:h) AND type='assert'""",
                h=sorted(wanted),
            )
        }
        entries |= frontier
    pairs = sorted({(e["issuer"], e["body"]["subject"]) for e in entries.values()})
    latest = {}
    for r in ctx.sql(
        """SELECT q.issuer,q.subject,e.hash,e.entry
           FROM jsonb_to_recordset(cast(:p AS jsonb)) AS q(issuer text,subject text)
           CROSS JOIN LATERAL (SELECT hash,entry FROM fed_entries x
             WHERE x.org=:org AND x.issuer=q.issuer AND x.subject=q.subject
             ORDER BY seq DESC LIMIT 1) e""",
        p=json.dumps([{"issuer": i, "subject": s} for i, s in pairs]),
    ):
        latest[r.issuer, r.subject] = r.hash
        if r.hash not in entries:
            # Needed only to compare contents with the statement it replaced.
            entries[r.hash] = r.entry
    retracted = set(
        ctx.sql(
            """SELECT t.hash FROM fed_entries r JOIN fed_entries t
                 ON t.org=r.org AND t.hash=r.target AND t.issuer=r.issuer
               WHERE r.org=:org AND r.type='retract' AND r.target=ANY(:h)""",
            h=sorted(entries),
        ).scalars()
    )
    issuers = {
        r["issuer"]: {
            "state": r["state"],
            "namespaces": r["policy"]["namespaces"],
            "max_silence_us": r["policy"]["max_silence_seconds"] * 1_000_000,
            "head_at_us": r["head_at_us"],
        }
        for r in (trusted[i] for i in {e["issuer"] for e in entries.values()})
    }
    return engine.judge(subject, entries, issuers, retracted, latest, time_us(ctx))
