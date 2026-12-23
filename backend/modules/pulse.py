"""Audit extensions. Sessions hold only declared identifiers, costs and evidence hashes."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import ConfigDict, Field, StrictBool

from backend import missions
from backend.core import Tenant
from backend.engines import pulse, recheck
from backend.modules.assurance import Key, observer_separation
from backend.modules.certification import digest
from backend.schemas import Digest, Id, Input, Money

router = APIRouter(prefix="/audit", tags=["Audit"])
KIND = "pulse_v1"
MAX_EVENTS = 1024


class VerifyBinding(Input):
    """Evidence counts only from sealed, current Verify missions on this commit and rule."""

    revision: Id
    criterion_sha256: Digest


class PulseSession(Input):
    model_config = ConfigDict(str_strip_whitespace=False)
    request_id: Id
    model_revision: Id
    capability: Id
    protocol_sha256: Digest
    observer: Key
    solo: StrictBool = False
    mixed_issuer_ack: StrictBool = False
    target_ppm: Annotated[int, Field(strict=True, ge=1, le=1_000_000)]
    ttl_seconds: Annotated[int, Field(strict=True, ge=1, le=31_536_000)]
    wait_seconds: Annotated[int, Field(strict=True, ge=0, le=31_536_000)] = 0
    items: dict[Id, Money | None] = Field(min_length=1, max_length=256)
    verify: VerifyBinding | None = None
    strata: dict[Id, Id] | None = Field(default=None, max_length=256)


OPTIONAL = ("verify", "strata")


class PulseOutcome(Input):
    model_config = ConfigDict(str_strip_whitespace=False)
    event_id: Id
    item: Id
    previous_revision: Annotated[int, Field(strict=True, ge=0, lt=MAX_EVENTS)]
    outcome: Literal["success", "failure", "unknown", "contradictory", "indirect"] | None = None
    evidence_sha256: Digest | None = None
    verify_job: Key | None = None


class SessionReceipt(Input):
    id: Digest
    plan_sha256: Digest
    registered_at_us: int
    separation: str


class ObservationReceipt(PulseOutcome):
    seq: int
    revision: int
    received_at_us: int
    expires_at_us: int
    kind: Literal["arrival", "correction"] | None = None
    verified_at_us: int | None = None


class RevocationNotice(Input):
    """Journal entry: Verify revoked the mission behind an admitted outcome."""

    kind: Literal["revocation"]
    event_id: Id
    item: Id
    verify_job: Key
    seq: int
    revoked_at_us: int
    detected_at_us: int


class RecordedSession(PulseSession):
    receipt: SessionReceipt


class PulseHistory(Input):
    session: RecordedSession
    events: list[ObservationReceipt | RevocationNotice]
    has_more: bool


class EvidenceState(Input):
    verify_job: Key
    outcome: str
    verified_at_us: int
    expires_at_us: int
    revoked_at_us: int | None
    valid_now: bool


class PulseStatus(SessionReceipt):
    seq: int
    as_of_us: int
    model_revision: Id
    capability: Id
    protocol_sha256: Digest
    population: int
    success_min: int
    success_max: int
    coverage_numerator: int
    counts: dict[str, int]
    debt: list[Id]
    evidence: dict[Id, EvidenceState] | None = None
    target_ppm: int
    cohort_target: Literal["met", "missed", "indeterminate"]
    awaiting_receipts: list[Id]
    further_checks: list[Id]
    min_successes_to_meet: int | None
    min_failures_to_miss: int | None
    can_execute: Literal[False]


class PulseComparison(Input):
    baseline: Digest
    candidate: Digest
    baseline_seq: int
    candidate_seq: int
    as_of_us: int
    separation: str
    population: int
    success_delta_min: int
    success_delta_max: int
    cohort_change: Literal["lower", "higher", "equal", "indeterminate"]
    coverage_delta: int
    can_execute: Literal[False]


class StratumDelta(Input):
    baseline_units: int
    candidate_units: int
    delta_min_ppm: int
    delta_max_ppm: int
    change: Literal["lower", "higher", "equal", "indeterminate"]


class StandardizedComparison(Input):
    baseline: Digest
    candidate: Digest
    as_of_us: int
    maturity_us: int
    comparable: bool
    reasons: list[str]
    mix_shift: bool | None = None
    late_evidence_excluded: dict[str, int] | None = None
    raw_delta_min_ppm: int | None = None
    raw_delta_max_ppm: int | None = None
    raw_change: Literal["lower", "higher", "equal", "indeterminate"] | None = None
    delta_min_ppm: int | None = None
    delta_max_ppm: int | None = None
    cohort_change: Literal["lower", "higher", "equal", "indeterminate"] | None = None
    strata: dict[Id, StratumDelta] = Field(default_factory=dict)
    can_execute: Literal[False]


class RecheckReport(Input):
    evaluated_at: str
    scope: Literal["declared_dependencies_only"]
    facts: dict[Id, str]
    claims: dict[Id, Literal["supported", "contradicted", "recheck"]]
    affected: list[Id]
    revalidate: list[Id]
    can_execute: Literal[False]


def time_us(ctx):
    return ctx.sql("SELECT (EXTRACT(EPOCH FROM clock_timestamp()) * 1000000)::bigint").scalar_one()


EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def to_us(iso):
    return (datetime.fromisoformat(iso) - EPOCH) // timedelta(microseconds=1)


def admit_verify(ctx, binding, item, job_id):
    """Return (outcome, evidence digest) only if Verify confirms the item now.

    A refused read is unavailability, never a failure. A valid certificate is not a
    success: the outcome is the item's own fixed label in the sealed mission.
    """
    if "verify" not in ctx.grants:
        raise HTTPException(403, "verify_unavailable")
    # Read-only view of this organization's Verify missions inside this transaction.
    internal = replace(
        ctx, role="manager", job_kind="verify_job", grants=["coverage", "contracts", "economics"]
    )
    try:
        body = internal.get("job", job_id)["body"]
    except HTTPException as exc:
        raise HTTPException(422, "evidence_not_found") from exc
    if "closed_at" not in body or "seal" not in body:
        raise HTTPException(409, "verify_open")
    scope = body.get("scope") or {}
    if scope.get("revision") != binding["revision"]:
        raise HTTPException(422, "revision_mismatch")
    if scope.get("rule_version") != binding["criterion_sha256"]:
        raise HTTPException(422, "rule_mismatch")
    label = (body.get("criteria_labels") or {}).get(item)
    if label is None or label[1] not in ("success", "failed"):
        raise HTTPException(422, "item_mismatch")
    if revocation_time(ctx, [job_id]):
        raise HTTPException(409, "evidence_revoked")
    try:
        consistent = missions.replay(job_id, internal)["matches"]
    except HTTPException as exc:
        raise HTTPException(409, "verify_inconsistent") from exc
    if not consistent:
        raise HTTPException(409, "verify_inconsistent")
    return ("success" if label[1] == "success" else "failure"), label[0]


def revocation_time(ctx, jobs):
    if not jobs:
        return {}
    rows = ctx.sql(
        """SELECT id, body->>'at' FROM resources WHERE org=:org
           AND kind='certificate_revocation' AND id = ANY(:ids)""",
        ids=list(jobs),
    ).tuples()
    return {job: to_us(at) for job, at in rows}


def pending_revocations(ctx, data):
    known = {e["verify_job"] for e in data["events"] if e.get("kind") == pulse.REVOCATION}
    used = {}
    for event in pulse.evidence(data):
        if "verify_job" in event and event["verify_job"] not in known:
            used.setdefault(event["verify_job"], event["item"])
    found = revocation_time(ctx, used)
    return [(job, used[job], at) for job, at in sorted(found.items(), key=lambda x: (x[1], x[0]))]


def journal_revocations(ctx, data, found):
    now = time_us(ctx)
    for job, item, at in found:
        data["events"].append(
            {
                "kind": pulse.REVOCATION,
                "event_id": "revocation:" + job,
                "item": item,
                "verify_job": job,
                "seq": len(data["events"]) + 1,
                "revoked_at_us": at,
                "detected_at_us": now,
            }
        )


def synced(ctx, session_id):
    """Read a session, journaling Verify revocations first. Locks only if one is new."""
    data = ctx.get(KIND, session_id)["body"]
    if data.get("verify") and pending_revocations(ctx, data):
        row = ctx.get(KIND, session_id, lock=True)
        data = row["body"]
        found = pending_revocations(ctx, data)
        if found:
            journal_revocations(ctx, data, found)
            ctx.save(row, data)
    return data


@router.post("/recheck", response_model=RecheckReport)
def recheck_claims(spec: recheck.RecheckInput, ctx: Tenant) -> dict[str, Any]:
    """Evaluate declared dependencies at server time. No execution permission."""
    ctx.allow("manager")
    now = ctx.sql("SELECT clock_timestamp()").scalar_one()
    return recheck.evaluate(spec, now) | {"evaluated_at": now.isoformat()}


@router.post("/pulse/sessions", response_model=SessionReceipt)
def register_session(spec: PulseSession, ctx: Tenant) -> dict[str, Any]:
    """Freeze a cohort. Item values are verification costs in micros, null if unavailable."""
    ctx.allow("manager")
    ident = digest([KIND, ctx.org, ctx.source, spec.request_id])
    # Unset optional bindings are omitted so T74 plans keep their digests.
    plan = spec.model_dump(exclude={k for k in OPTIONAL if getattr(spec, k) is None})
    if spec.strata is not None and spec.strata.keys() != spec.items.keys():
        raise HTTPException(422, "strata_must_cover_items")
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token=KIND + ident)
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
        kind=KIND,
        id=ident,
    ).scalar_one_or_none()
    if previous:
        if previous["receipt"]["plan_sha256"] != digest(plan):
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return previous["receipt"]
    receipt = {
        "id": ident,
        "plan_sha256": digest(plan),
        "separation": observer_separation(ctx, "audit", spec),
        "registered_at_us": time_us(ctx),
    }
    ctx.create(KIND, plan | {"receipt": receipt, "events": []}, id=ident)
    return receipt


@router.post(
    "/pulse/{session_id}/observe",
    response_model=ObservationReceipt,
    response_model_exclude_unset=True,
)
def record_verified_outcome(session_id: Digest, spec: PulseOutcome, ctx: Tenant) -> dict[str, Any]:
    """Append one observer report or correction. Indirect signals never count as success."""
    ctx.allow("observer")
    row = ctx.get(KIND, session_id, lock=True)
    data = row["body"]
    if data["observer"] != ctx.source:
        raise HTTPException(403, "observer_not_assigned")
    payload = spec.model_dump(exclude_none=True)
    binding = data.get("verify")
    revision = 0
    events = data["events"]
    for event in pulse.evidence(data):
        if event["event_id"] == spec.event_id:
            # An exact retry returns the original receipt. It never re-checks or re-credits:
            # the current status applies Verify revocations independently.
            if any(event.get(key) != value for key, value in payload.items()):
                raise HTTPException(409, "event_id_conflict")
            ctx.replay = True
            return event
        if event["item"] == spec.item:
            revision = event["revision"]
    if binding is None:
        if spec.verify_job is not None:
            raise HTTPException(422, "verify_session_mismatch")
        if spec.outcome is None or spec.evidence_sha256 is None:
            raise HTTPException(422, "outcome_required")
    elif spec.verify_job is None:
        raise HTTPException(422, "verify_job_required")
    if spec.item not in data["items"]:
        raise HTTPException(422, "outside_cohort")
    if len(events) >= MAX_EVENTS:
        raise HTTPException(409, "session_full")
    if spec.previous_revision != revision:
        raise HTTPException(409, "stale_outcome")
    extra = {}
    if binding is not None:
        outcome, evidence = admit_verify(ctx, binding, spec.item, spec.verify_job)
        if spec.outcome not in (None, outcome) or spec.evidence_sha256 not in (None, evidence):
            raise HTTPException(409, "outcome_mismatch")
        payload |= {"outcome": outcome, "evidence_sha256": evidence}
        extra = {"kind": "arrival" if revision == 0 else "correction"}
    if any(
        e["item"] == spec.item
        and (
            e["evidence_sha256"] == payload["evidence_sha256"]
            or (binding is not None and e.get("verify_job") == spec.verify_job)
        )
        for e in pulse.evidence(data)
    ):
        raise HTTPException(409, "reused_evidence")
    if binding is not None:
        found = pending_revocations(ctx, data)
        journal_revocations(ctx, data, found)
    now = time_us(ctx)
    record = (
        payload
        | extra
        | {
            "revision": revision + 1,
            "seq": len(events) + 1,
            "received_at_us": now,
            "expires_at_us": now + data["ttl_seconds"] * 1_000_000,
        }
    )
    if binding is not None:
        record["verified_at_us"] = now
    events.append(record)
    ctx.save(row, data)
    return record


@router.get(
    "/pulse/{session_id}/status", response_model=PulseStatus, response_model_exclude_unset=True
)
def capability_status(
    session_id: Digest, ctx: Tenant, as_of_us: int | None = None
) -> dict[str, Any]:
    """Finite cohort bounds, evidence debt and cheapest available checks.

    Without as_of_us: valid now, after journaling Verify revocations. With it: the view
    at that instant, using only evidence received by then.
    """
    ctx.allow("manager")
    data = synced(ctx, session_id)
    now = time_us(ctx)
    if as_of_us is not None:
        if not 0 <= as_of_us <= now:
            raise HTTPException(422, "invalid_as_of")
        now = as_of_us
    return (
        pulse.summarize(data, now)
        | data["receipt"]
        | {
            "as_of_us": now,
            "seq": sum(1 for e in data["events"] if _seen(e, now)),
            "model_revision": data["model_revision"],
            "capability": data["capability"],
            "protocol_sha256": data["protocol_sha256"],
        }
    )


@router.get(
    "/pulse/{session_id}/history", response_model=PulseHistory, response_model_exclude_unset=True
)
def capability_history(session_id: Digest, ctx: Tenant, after: int = 0) -> dict[str, Any]:
    """Frozen protocol and up to 100 subsequent observer reports in receipt order."""
    ctx.allow("manager")
    data = synced(ctx, session_id)
    events = data.pop("events")
    if not 0 <= after <= len(events):
        raise HTTPException(422, "invalid_cursor")
    page = events[after : after + 100]
    return {"session": data, "events": page, "has_more": after + len(page) < len(events)}


@router.get("/pulse/{baseline}/compare/{candidate}", response_model=PulseComparison)
def compare_sessions(baseline: Digest, candidate: Digest, ctx: Tenant) -> dict[str, Any]:
    """Compare two distinct matched cohorts in one database snapshot."""
    ctx.allow("manager")
    if baseline == candidate:
        raise HTTPException(422, "same_session")
    rows = dict(
        ctx.sql(
            "SELECT id,body FROM resources WHERE org=:org AND kind=:kind AND id IN (:a,:b)",
            kind=KIND,
            a=baseline,
            b=candidate,
        )
        .tuples()
        .all()
    )
    if len(rows) != 2:
        raise HTTPException(404, "not_found")
    now = time_us(ctx)
    try:
        result = pulse.compare(rows[baseline], rows[candidate], now)
    except ValueError as exc:
        raise HTTPException(422, "unmatched_cohorts") from exc
    return result | {
        "as_of_us": now,
        "baseline": baseline,
        "candidate": candidate,
        "baseline_seq": len(rows[baseline]["events"]),
        "candidate_seq": len(rows[candidate]["events"]),
    }


def _seen(event, now):
    return event.get("detected_at_us", event.get("received_at_us", 0)) <= now


@router.get("/pulse/{baseline}/standardized/{candidate}", response_model=StandardizedComparison)
def compare_standardized(baseline: Digest, candidate: Digest, ctx: Tenant) -> dict[str, Any]:
    """Equal-maturity, mix-adjusted comparison of cohorts with different units.

    Returns comparable=false with reasons when no defensible comparison exists.
    A lower rate is never attributed to a cause.
    """
    ctx.allow("manager")
    if baseline == candidate:
        raise HTTPException(422, "same_session")
    a, b = synced(ctx, baseline), synced(ctx, candidate)
    now = time_us(ctx)
    return pulse.standardized(a, b, now) | {
        "as_of_us": now,
        "baseline": baseline,
        "candidate": candidate,
    }
