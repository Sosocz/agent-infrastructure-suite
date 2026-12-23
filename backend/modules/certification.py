"""Policy 3 only. Read-only planning and a versioned decision over the admitted evidence."""

import os
from fractions import Fraction
from math import ceil
from pathlib import Path
from typing import Any

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from fastapi import APIRouter, HTTPException
from pydantic import Field

from backend import attestations, history, issuers, missions
from backend.canonical import utf8_digest
from backend.core import Tenant
from backend.engines import economics, trust
from backend.schemas import Id, Input, Money

router = APIRouter(prefix="/jobs", tags=["Certification"])


def digest(value):
    return utf8_digest(value)


def read_job(ctx, id):
    ctx.allow("manager")
    if not {"contracts", "coverage", "economics"} <= set(ctx.grants):
        raise HTTPException(403, "certification_requires_three_modules")
    job = ctx.get("job", id, lock=True)
    body = job["body"]
    if body.get("policy", 1) != 3:
        raise HTTPException(409, "historical_policy")
    if "contract" not in body:
        raise HTTPException(409, "contract_required")
    return job


class Inspection(Input):
    prices: dict[Id, Money] = Field(
        max_length=100000, description="Exact per-item costs, in micro-euros."
    )
    available_micros: Money | None = None


@router.post("/{id}/inspection-plan")
def plan(id: str, spec: Inspection, ctx: Tenant) -> dict[str, Any]:
    """Conditional minimum for coverage and critical obligations only. Never executes a purchase."""
    job = read_job(ctx, id)
    body = job["body"]
    history.require_open(body)
    p = missions.project(ctx, job)
    cov = p["coverage"]
    report = missions.evaluate(ctx, job, p)
    if report["decision"] == "reject":
        return {"status": "infeasible", "reasons": report["violations"]}
    if report["threshold_state"] == "fail" or set(cov["impossible_items"]).intersection(
        body["critical"]
    ):
        return {
            "status": "infeasible",
            "reasons": ["current_evidence"],
            "journal_offset": p["ordinal"],
        }
    if cov["conflicts"]:
        return {"status": "resolve_conflicts", "items": cov["conflicts"]}
    pending = set(cov["missing"]) - set(cov["impossible_items"])
    if spec.prices.keys() != pending:
        raise HTTPException(422, "prices_must_cover_exactly_pending_items")
    target = ceil(Fraction(str(body["contract"]["minimum_coverage"])) * cov["total_weight"])
    deficit = max(0, target - cov["verified_weight"])
    try:
        optimum = economics.minimum_inspection(
            {i: body["items"][i] for i in pending},
            spec.prices,
            deficit,
            mandatory=cov["critical_missing"],
        )
    except ValueError as exc:
        raise HTTPException(422, "inspection_limit") from exc
    if optimum is None:
        return {"status": "infeasible"}
    cap = body["contract"].get("maximum_cost_micros")
    floor = p["costs"]["cost_lower_micros"] + optimum["cost_micros"]
    return {
        **optimum,
        "deficit": deficit,
        "status": "optimistic",
        "journal_offset": p["ordinal"],
        "exceeds_contract_even_at_lower_bound": cap is not None and floor > cap,
        "within_declared_allowance": None
        if spec.available_micros is None
        else optimum["cost_micros"] <= spec.available_micros,
    }


class Revocation(Input):
    reason: Id


@router.post("/{id}/revoke-certificate")
def revoke(id: str, spec: Revocation, ctx: Tenant) -> dict[str, str]:
    job = read_job(ctx, id)
    if "seal" not in job["body"]:
        raise HTTPException(409, "job_open")
    now = ctx.sql("SELECT clock_timestamp()").scalar_one().isoformat()
    return ctx.create(
        "certificate_revocation",
        {"at": now, "reason": spec.reason, "seal": job["body"]["seal"]["digest"]},
        id=id,
    )


@router.get("/{id}/certificate")
def certificate(id: str, ctx: Tenant) -> dict[str, Any]:
    """Evidence report, not a cryptographic signature or proof of semantic correctness."""
    job = read_job(ctx, id)
    body = job["body"]
    projection = missions.project(ctx, job)
    report = missions.check_contract(ctx, job, projection)
    bill = projection["costs"]
    cov = projection["coverage"]
    closed = "closed_at" in body
    rules = body["contract"]
    checks = {
        "closed": True if closed else None,
        "contract": {"accept": True, "reject": False, "unknown": None}[report["decision"]],
    }
    # A missing proof at the agreed closure is a breach of the proof requirement.
    # It says nothing about whether the underlying work occurred.
    violations = set(report["violations"])
    audit = report.get("certification")
    if audit:
        # Statistical mode: the sample audit replaces the exhaustive coverage check, never both.
        checks["sample_audit"] = (
            True if audit["state"] in ("certified", "proved") else False if closed else None
        )
    else:
        checks["coverage"] = {
            "pass": True,
            "fail": False if closed else None,
            "unknown": False if closed else None,
        }[report["threshold_state"]]
    checks["consistent_evidence"] = (False if closed else None) if cov["conflicts"] else True
    if body["critical"]:
        checks["critical"] = (False if closed else None) if cov["critical_missing"] else True
    if rules.get("human_review"):
        checks["review"] = True if projection["reviewed"] else False if closed else None
    if rules.get("output_format"):
        checks["format"] = (False if closed else None) if "format" in violations else True
    if rules.get("deadline_seconds"):
        checks["deadline"] = False if "deadline" in violations else True if closed else None
    cap = rules.get("maximum_cost_micros")
    if cap is not None:
        checks["budget"] = {"pass": True, "fail": False, "unknown": None}[
            economics.budget_state(bill, cap)
        ]
    if body["expected_sources"]:
        checks["reconciliation"] = True if bill["ledger_complete"] else None
    if closed:
        checks["replay"] = missions.replay(id, ctx)["matches"]
    revocation = ctx.sql(
        """SELECT body FROM resources WHERE kind='certificate_revocation'
                    AND org=:org AND id=:id""",
        id=id,
    ).scalar_one_or_none()
    checks["not_revoked"] = revocation is None
    checks.setdefault("replay", None)
    rows = list(missions.evidence(ctx, id))
    validators = sorted(
        {(r["source"], r["role"]) for r in rows if r["role"] in ("reviewer", "observer")}
    )
    verdict = trust.assess(checks)
    if verdict["decision"] == "unknown":
        verdict["decision"] = "pending"
    return {
        **verdict,
        "checks": checks,
        "certification": audit or {"mode": "exhaustive", "guarantee": "exact"},
        "mandatory": sorted(checks),
        "advisory": {
            "versioned": body.get("scope") is not None,
            "ledger_complete": bill["ledger_complete"],
        },
        "review_digest": history.review_target(job, rows),
        "validators": [{"key_id": key, "role": role} for key, role in validators],
        "created_at": job["created_at"],
        "closed_at": body.get("closed_at"),
        "job_id": id,
        "scope": body.get("scope"),
        "rules_version": history.version(body),
        "contract_digest": digest(rules),
        "manifest_digest": digest(
            [body["items"], body["critical"], body["scope"], body["expected_sources"]]
        ),
        "journal_offset": projection["ordinal"],
        "snapshot": body.get("seal"),
        "revocation": revocation,
        "report": report,
        "ledger": bill,
        "confirmed_micros_per_validated_item": economics.unit_cost(
            bill["billed_micros"], cov["validated"]
        )
        if bill["ledger_complete"]
        else None,
        "missing_sources": sorted(
            set(body["expected_sources"]) - set(projection["finalized_sources"])
        ),
        "coverage": cov,
        "unresolved": sorted(
            set(cov["missing"]) - set(cov["impossible_items"]) - set(cov["conflicts"])
        ),
        "signed": False,
    }


def trust_registry():
    try:
        path = Path(os.environ["AIS_CERTIFICATE_TRUST_FILE"])
        return attestations.Registry.model_validate(attestations.parse(path.read_bytes()))
    except (OSError, ValueError, KeyError, RecursionError) as exc:
        raise HTTPException(503, "certificate_trust_unavailable") from exc


def public_registry(conn, org):
    try:
        if issuers.configured():
            return issuers.registry(conn, org)
        return attestations.Registry(
            keys=[k for k in trust_registry().keys if k.organization == org]
        )
    except ValueError as exc:
        raise HTTPException(503, "certificate_trust_unavailable") from exc


def signing_key():
    try:
        path = Path(os.environ["AIS_SIGNING_KEY_FILE"])
        return load_pem_private_key(path.read_bytes(), password=None)
    except (OSError, KeyError, TypeError, ValueError, UnsupportedAlgorithm) as exc:
        raise HTTPException(503, "signing_unavailable") from exc


def export_facts(report, org, issued_at):
    cov = report["coverage"]
    bill = report["ledger"]
    rules = report["report"]["rules"]
    seal = report["snapshot"]
    return {
        "organization": org,
        "job_id": report["job_id"],
        "scope": report["scope"],
        "issued_at": issued_at,
        "closed_at": report["closed_at"],
        "policy": "3",
        "rules_version": report["rules_version"],
        "rules": {
            k: str(v) if type(v) is int else v for k, v in rules.items() if k != "certification"
        },
        "contract_digest": report["contract_digest"],
        "manifest_digest": report["manifest_digest"],
        "snapshot_digest": seal["digest"],
        "event_count": str(seal["event_count"]),
        "journal_offset": str(report["journal_offset"])
        if report["journal_offset"] is not None
        else None,
        "evidence_digest": digest(
            [
                report["review_digest"],
                report["validators"],
                report["unresolved"],
                cov["conflicts"],
                cov["impossible_items"],
                report["missing_sources"],
            ]
        ),
        "checks": report["checks"],
        "decision": report["decision"],
        "coverage_lower": cov["coverage_lower"],
        "coverage_upper": cov["coverage_upper"],
        "cost_lower_micros": str(bill["cost_lower_micros"]),
        "cost_upper_micros": None
        if bill["cost_upper_micros"] is None
        else str(bill["cost_upper_micros"]),
        "ledger_complete": bill["ledger_complete"],
    } | guarantee(report)


def guarantee(report):
    audit = report["certification"]
    if audit["mode"] != "statistical":
        return {}
    return {
        "guarantee": {
            "kind": "statistical",
            "method": audit["method"],
            "risk_limit": audit["risk_limit"],
            "prior_a": str(audit["prior"][0]),
            "prior_b": str(audit["prior"][1]),
            "population": str(audit["population"]),
            "tolerance": str(audit["tolerance"]),
            "checked": str(audit["checked"]),
            "defects": str(audit["defects"]),
            "state": audit["state"],
            "seed_digest": audit.get("seed_digest"),
            **(
                {
                    "strata": [
                        {
                            "name": name,
                            "risk_limit": group["allocated"],
                            **{
                                k: str(group[k])
                                for k in ("population", "tolerance", "checked", "defects")
                            },
                        }
                        for name, group in sorted(audit["strata"].items())
                    ]
                }
                if "strata" in audit
                else {}
            ),
        }
    }


@router.post("/{id}/certificate/export")
def export_certificate(id: str, ctx: Tenant) -> attestations.SignedCertificate:
    """Sign the replayed closed decision without modifying the original receipt."""
    report = certificate(id, ctx)
    if not report["snapshot"]:
        raise HTTPException(409, "job_open")
    if report["revocation"] or not report["checks"]["replay"]:
        raise HTTPException(409, "revoked_or_inconsistent")
    registry = public_registry(ctx.conn, ctx.org)
    now = ctx.sql("SELECT clock_timestamp()").scalar_one().isoformat()
    try:
        key = issuers.private(registry) if issuers.configured() else signing_key()
        return attestations.sign(export_facts(report, ctx.org, now), key, registry)
    except (ValueError, TypeError, UnsupportedAlgorithm, OSError) as exc:
        raise HTTPException(503, "signing_unavailable") from exc


@router.post("/{id}/certificate/verify")
def verify_certificate(
    id: str, spec: attestations.SignedCertificate, ctx: Tenant
) -> dict[str, Any]:
    """Compare an authorized signature with the current, locked mission state."""
    report = certificate(id, ctx)
    try:
        result = attestations.verify(
            spec,
            public_registry(ctx.conn, ctx.org),
            organization=ctx.org,
            job_id=id,
            scope=report["scope"],
        )
    except (ValueError, RecursionError) as exc:
        raise HTTPException(422, "invalid_certificate") from exc
    claims = result["claims"]
    if report["revocation"] or result["key_state"] == "revoked":
        status = "revoked"
    elif not report["snapshot"] or not report["checks"]["replay"]:
        status = "inconsistent"
    elif result["key_state"] != "active":
        status = "unknown"
    else:
        expected = export_facts(report, ctx.org, claims["issued_at"])
        status = "current" if all(claims[k] == v for k, v in expected.items()) else "inconsistent"
    return {**result, "current_validity": status}
