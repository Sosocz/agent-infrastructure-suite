"""Tenant-local artifact bytes bound to a current publisher's Signal digest.

Integrity and freshness of declared observations are checked at each read.
An observation's truth and completeness remain properties of its publisher.
"""

import base64
import binascii
from hashlib import sha256
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import Field

from backend.core import Tenant
from backend.engines.recheck import RecheckFact
from backend.modules import signal, signal_journal
from backend.modules.certification import digest
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/audit/cache", tags=["Audit"])
KIND = "artifact_cache_v1"


class Artifact(Input):
    feed: Digest
    fact: Id
    artifact_sha256: Digest
    content_b64: Annotated[str, Field(max_length=349528)]


def decode(content, expected):
    try:
        raw = base64.b64decode(content, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, "invalid_artifact_encoding") from exc
    if len(raw) > 262144:
        raise HTTPException(422, "artifact_too_large")
    if sha256(raw).hexdigest() != expected:
        raise HTTPException(422, "artifact_digest_mismatch")
    return raw


def latest(data, event, expected):
    # A source may renew its observation of unchanged bytes with digest.observation_id.
    # The complete digest remains bound to the bytes, independently of observation identity.
    if event is None or event["version"].split(".", 1)[0] != expected:
        raise HTTPException(409, "artifact_source_changed")
    publisher = data["publisher"]
    if event["publisher"] != publisher:
        raise HTTPException(409, "artifact_authority_changed")
    return event


def current(ctx, feed, fact, expected):
    data = ctx.get(signal.KIND, feed, lock=True)["body"]
    event = latest(data, signal_journal.latest_event(ctx, feed, data, fact), expected)
    publisher = data["publisher"]
    valid = ctx.sql(
        """SELECT 1 FROM api_keys WHERE org=:org AND id=:publisher
           AND role='observer' AND NOT revoked AND 'audit'=ANY(modules) FOR SHARE""",
        publisher=publisher,
    ).first()
    if not valid:
        raise HTTPException(409, "artifact_authority_unavailable")
    now = ctx.sql("SELECT clock_timestamp()").scalar_one()
    fact_spec = RecheckFact.model_validate({k: event[k] for k in signal.FIELDS})
    if fact_spec.state(now) != "present":
        raise HTTPException(409, "artifact_source_unusable")
    return publisher, event["seq"], now.isoformat()


@router.post("")
def publish(spec: Artifact, ctx: Tenant) -> dict[str, Any]:
    ctx.allow("manager")
    raw = decode(spec.content_b64, spec.artifact_sha256)
    publisher, seq, _ = current(ctx, spec.feed, spec.fact, spec.artifact_sha256)
    ident = digest([KIND, ctx.org, spec.feed, spec.fact, spec.artifact_sha256, publisher])
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token=KIND + ident)
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
        kind=KIND,
        id=ident,
    ).scalar_one_or_none()
    if previous:
        ctx.replay = True
        return previous["receipt"]
    receipt = {
        "id": ident,
        "feed": spec.feed,
        "fact": spec.fact,
        "artifact_sha256": spec.artifact_sha256,
        "size_bytes": len(raw),
        "publisher": publisher,
        "source_seq": seq,
    }
    ctx.create(
        KIND,
        {"receipt": receipt, "content_b64": base64.b64encode(raw).decode("ascii")},
        id=ident,
    )
    return receipt


@router.get("/{id}")
def fetch(id: Digest, ctx: Tenant) -> dict[str, Any]:
    ctx.allow("manager")
    stored = ctx.get(KIND, id)["body"]
    receipt = stored["receipt"]
    publisher, seq, at = current(ctx, receipt["feed"], receipt["fact"], receipt["artifact_sha256"])
    if publisher != receipt["publisher"]:
        raise HTTPException(409, "artifact_authority_changed")
    decode(stored["content_b64"], receipt["artifact_sha256"])
    return receipt | {
        "content_b64": stored["content_b64"],
        "validated_seq": seq,
        "validated_at": at,
        "scope": "tenant_local_signal_bound_bytes",
        "can_execute": False,
    }


class LocalDigest(Input):
    id: Digest
    artifact_sha256: Digest


class CheckBatch(Input):
    items: list[LocalDigest] = Field(min_length=1, max_length=32)


@router.post("/check")
def check_batch(spec: CheckBatch, ctx: Tenant) -> dict[str, Any]:
    """Check client-computed digest bindings at one database instant, without returning bytes."""
    ctx.allow("manager")
    expected = {item.id: item.artifact_sha256 for item in spec.items}
    if len(expected) != len(spec.items):
        raise HTTPException(422, "duplicate_artifact")
    receipts = {
        row["id"]: row
        for row in ctx.sql(
            """SELECT body->'receipt' FROM resources WHERE org=:org AND kind=:kind AND id=ANY(:ids)""",
            kind=KIND,
            ids=list(expected),
        ).scalars()
    }
    if expected.keys() != receipts.keys():
        raise HTTPException(404, "not_found")
    feeds = {row["feed"] for row in receipts.values()}
    # Match the Signal write order, lock every feed before looking up current publishers.
    sources = {
        i: body
        for i, body in ctx.sql(
            """SELECT id,body FROM resources WHERE org=:org AND kind=:kind AND id=ANY(:ids)
           ORDER BY id FOR SHARE""",
            kind=signal.KIND,
            ids=sorted(feeds),
        )
    }
    if sources.keys() != feeds:
        raise HTTPException(409, "artifact_source_changed")
    publishers = {v["publisher"] for v in sources.values()}
    active = ctx.sql(
        """SELECT id FROM api_keys WHERE org=:org AND id=ANY(:ids) AND role='observer'
           AND NOT revoked AND 'audit'=ANY(modules) ORDER BY id FOR SHARE""",
        ids=sorted(publishers),
    ).all()
    if len(active) != len(publishers):
        raise HTTPException(409, "artifact_authority_unavailable")
    events = signal_journal.latest_batch(
        ctx, sources, [(r["feed"], r["fact"]) for r in receipts.values()]
    )
    now = ctx.sql("SELECT clock_timestamp()").scalar_one()
    results = []
    for ident, checksum in expected.items():
        receipt = receipts[ident]
        if receipt["artifact_sha256"] != checksum:
            raise HTTPException(409, "local_digest_mismatch")
        data = sources[receipt["feed"]]
        event = latest(data, events[receipt["feed"], receipt["fact"]], checksum)
        if receipt["publisher"] != data["publisher"]:
            raise HTTPException(409, "artifact_authority_changed")
        if RecheckFact.model_validate({k: event[k] for k in signal.FIELDS}).state(now) != "present":
            raise HTTPException(409, "artifact_source_unusable")
        results.append({"id": ident, "validated_seq": event["seq"]})
    return {
        "items": results,
        "validated_at": now.isoformat(),
        "scope": "client_digest_against_current_signal",
        "can_execute": False,
    }
