"""Single-capability façades using the mission engine with isolated resource kinds."""

from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, StrictBool

from backend import attestations, audit_family, missions
from backend.core import Tenant
from backend.modules import agent_contract as contracts
from backend.modules import certification
from backend.schemas import Digest, Event, Id, Input, Job, Scope

router = APIRouter()
shared = APIRouter()
Key = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class Observation(Event):
    # Existing untagged missions keep their original three-field scope.
    scope: attestations.ObservedScope | Scope


class Preparation(Input):
    solo: StrictBool = False
    mixed_issuer_ack: StrictBool = False
    request_id: Id
    observer: Key
    critical: list[Id] = Field(default_factory=list, max_length=100000)


class Verify(Preparation):
    revision: Id
    criterion_sha256: Digest
    artifacts: dict[Id, Digest] | None = Field(default=None, min_length=1, max_length=100000)
    criteria_items: list[Id] | None = Field(default=None, min_length=1, max_length=10000)


class Stratum(Input):
    items: list[Id] = Field(min_length=1, max_length=100000)
    tolerance: int = Field(strict=True, ge=0, le=99999)
    risk: Decimal = Field(gt=0, le=Decimal("0.2"), decimal_places=9)


class Audit(Preparation):
    strata: dict[Id, Stratum] | None = Field(default=None, min_length=1, max_length=128)
    consent: StrictBool
    campaign: audit_family.Campaign
    minimum_coverage: str = Field(max_length=32)
    risk_limit: str = Field(max_length=32)


def engine(ctx, product):
    # This internal context is usable only inside a single authorized product route.
    # A legacy job ID cannot resolve here or vice versa, including through /events.
    return replace(ctx, job_kind=product + "_job", grants=["coverage", "contracts", "economics"])


def observer_separation(ctx, product, spec):
    creators = ctx.sql(
        """SELECT o.created_by,m.created_by FROM api_keys o JOIN api_keys m ON m.org=o.org
        WHERE o.org=:org AND m.id=:source AND o.id=:observer AND NOT o.revoked
        AND o.role='observer' AND :product=ANY(o.modules)
        FOR SHARE OF o""",
        observer=spec.observer,
        product=product,
    ).first()
    if not creators:
        raise HTTPException(422, "invalid_or_shared_observer")
    mixed = (creators[0] is None) != (creators[1] is None)
    if mixed != spec.mixed_issuer_ack:
        raise HTTPException(422, "mixed_issuer_ack_mismatch")
    if mixed:
        separation = "mixed_issuer_explicit"
    elif creators[0] is None:
        separation = "operator_issued"
    elif creators[0] == creators[1]:
        if not spec.solo:
            raise HTTPException(422, "invalid_or_shared_observer")
        separation = "same_member_explicit"
    else:
        separation = "distinct_member"
    if spec.solo and separation != "same_member_explicit":
        raise HTTPException(422, "solo_requires_same_member")
    return separation


def prepare(ctx, product, spec, manifest, rules):
    ctx.allow("manager")
    ident = certification.digest([product, ctx.source, spec.request_id])
    # Omit inactive flags to preserve the original request digests on retries.
    inactive = {k for k in ("solo", "mixed_issuer_ack") if not getattr(spec, k)}
    if isinstance(spec, Audit) and spec.strata is None:
        inactive.add("strata")
    open_outputs = isinstance(spec, Verify) and spec.criteria_items is not None
    if isinstance(spec, Verify):
        if open_outputs == (spec.artifacts is not None):
            raise HTTPException(422, "choose_one_manifest")
        inactive.add("artifacts" if open_outputs else "criteria_items")
    population = spec.criteria_items if open_outputs else manifest.artifacts
    if len(set(population)) != len(population):
        raise HTTPException(422, "duplicate_item")
    fp = certification.digest(spec.model_dump(mode="json", exclude=inactive))
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token="prepare:" + ident)
    previous = ctx.sql(
        """SELECT body FROM resources WHERE org=:org AND kind='assurance_request'
            AND id=:id""",
        id=ident,
    ).scalar_one_or_none()
    if previous:
        if previous["digest"] != fp:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return previous["response"]
    separation = observer_separation(ctx, product, spec)
    if len(set(spec.critical)) != len(spec.critical) or not set(spec.critical) <= set(population):
        raise HTTPException(422, "invalid_critical")
    scope = Scope(
        revision=manifest.revision,
        rule_version=manifest.criterion_sha256,
        data_version=certification.digest(
            [
                "ais.criteria.v1" if open_outputs else "ais.assurance.v1",
                product,
                spec.observer,
                population,
                sorted(spec.critical),
            ]
        ),
    )
    strata = {}
    if isinstance(spec, Audit) and spec.strata:
        strata = spec.model_dump(mode="json")["strata"]
        for name, group in spec.strata.items():
            strata[name]["risk"] = format(group.risk.normalize(), "f")
        scope.data_version = certification.digest(["ais.strata.v1", scope.data_version, strata])
    internal = engine(ctx, product)
    job = Job(scope=scope, items=dict.fromkeys(population, 1), critical=spec.critical)
    result = contracts.create_mission(contracts.ContractMission(job=job, contract=rules), internal)
    row = internal.get("job", result["id"], lock=True)
    bound = scope.model_dump() | {"observer": spec.observer, "separation": separation}
    internal.save(
        row,
        row["body"]
        | {"scope": bound, "observer": spec.observer}
        | ({"strata": strata} if strata else {})
        | (
            {"criteria_labels": {}, "audit_manifest": {}}
            if open_outputs
            else {"audit_manifest": manifest.artifacts}
        ),
    )
    response = result | {"scope": bound, "observer": spec.observer}
    ctx.create("assurance_request", {"digest": fp, "response": response}, id=ident)
    return response


@router.post("/verify/prepare", tags=["Verify"])
def verify_prepare(spec: Verify, ctx: Tenant) -> dict[str, Any]:
    """Bind either known digests or open output IDs to a rule and named observer."""
    return prepare(ctx, "verify", spec, spec, contracts.ContractRules())


@router.post("/audit/prepare", tags=["Audit"])
def audit_prepare(spec: Audit, ctx: Tenant) -> dict[str, Any]:
    """Require prior statistical consent, campaign budget and a complete manifest."""
    if spec.consent is not True:
        raise HTTPException(422, "consent_required")
    try:
        rules = contracts.ContractRules(
            minimum_coverage=spec.minimum_coverage,
            certification=contracts.Certification(
                mode="statistical", risk_limit=spec.risk_limit, campaign=spec.campaign
            ),
        )
    except ValueError as exc:
        raise HTTPException(422, "invalid_statistical_policy") from exc
    if spec.strata:
        groups = spec.strata.values()
        items = [k for group in groups for k in group.items]
        if (
            len(items) != len(set(items))
            or set(items) != set(spec.campaign.artifacts) - set(spec.critical)
            or any(g.tolerance >= len(g.items) for g in groups)
            or sum(g.risk for g in groups) > rules.certification.risk_limit
            or sum(g.tolerance for g in groups)
            > len(items) * (1 - Fraction(rules.minimum_coverage))
        ):
            raise HTTPException(422, "invalid_strata")
    return prepare(ctx, "audit", spec, spec.campaign, rules)


@router.post("/audit/{id}/start", tags=["Audit"])
def start(id: Key, ctx: Tenant) -> dict[str, Any]:
    """Draw once under the reserved family risk budget."""
    return contracts.start_audit(id, engine(ctx, "audit"))


def product_for(request):
    return (
        request.scope["path"]
        .removeprefix(request.scope.get("root_path", ""))
        .strip("/")
        .split("/")[1]
    )


@shared.post("/observe")
def observe(event: Observation, request: Request, ctx: Tenant) -> dict[str, bool]:
    """Accept only scoped, authenticated item evidence from the bound observer."""
    ctx.allow("observer")
    if not event.data.items or event.data.charges or event.data.reconciliation:
        raise HTTPException(422, "items_only")
    product = product_for(request)
    internal = engine(ctx, product)
    row = internal.get("job", event.job_id, lock=True)
    body = row["body"]
    if body["observer"] != ctx.source:
        raise HTTPException(403, "observer_not_assigned")
    if product == "audit" and "audit" not in body:
        raise HTTPException(409, "draw_required")
    if "criteria_labels" in body:
        # The job lock serializes first observations, including critical items.
        # Save before missions.record so its existing manifest check applies.
        labels = dict(body["criteria_labels"])
        for item in event.data.items:
            if item.item not in body["items"]:
                raise HTTPException(422, "unexpected_item")
            if item.status == "skipped" and item.sha256 is None:
                continue
            if item.status not in ("failed", "success") or not item.sha256:
                raise HTTPException(422, "criterion_result_required")
            pair = [item.sha256, item.status]
            if labels.setdefault(item.item, pair) != pair:
                raise HTTPException(409, "criterion_result_fixed")
        if labels != body["criteria_labels"]:
            internal.save(
                row,
                body
                | {
                    "criteria_labels": labels,
                    "audit_manifest": {k: v[0] for k, v in labels.items()},
                },
            )
    result = missions.record(event, internal)
    ctx.replay = result["duplicate"]
    return result


@shared.get("/{id}/status")
def status(id: Key, request: Request, ctx: Tenant) -> dict[str, Any]:
    """Show omissions and contradictions. Only the drawn prefix counts towards an audit."""
    product = product_for(request)
    internal = engine(ctx, product)
    report = certification.certificate(id, internal)
    if product == "audit":
        report["audit"] = contracts.audit_status(id, internal)
    return report


@shared.post("/{id}/finalize")
def finalize(id: Key, request: Request, ctx: Tenant) -> dict[str, Any]:
    """Seal the mission even when evidence is incomplete. Check the returned decision."""
    product = product_for(request)
    internal = engine(ctx, product)
    body = internal.get("job", id, lock=True)["body"]
    if product == "audit" and "audit" not in body:
        raise HTTPException(409, "draw_required")
    ctx.replay = "closed_at" in body
    missions.close_job(id, internal)
    return certification.certificate(id, internal)


@shared.post("/{id}/certificate")
def export(id: Key, request: Request, ctx: Tenant) -> attestations.SignedCertificate:
    """Sign the sealed decision with the existing issuer. A signature may cover a refusal."""
    return certification.export_certificate(id, engine(ctx, product_for(request)))


@shared.post("/{id}/revoke")
def revoke(
    id: Key, spec: certification.Revocation, request: Request, ctx: Tenant
) -> dict[str, str]:
    return certification.revoke(id, spec, engine(ctx, product_for(request)))


@shared.post("/{id}/check")
def check(
    id: Key, spec: attestations.SignedCertificate, request: Request, ctx: Tenant
) -> dict[str, Any]:
    return certification.verify_certificate(id, spec, engine(ctx, product_for(request)))


router.include_router(shared, prefix="/verify", tags=["Verify"])
router.include_router(shared, prefix="/audit", tags=["Audit"])
