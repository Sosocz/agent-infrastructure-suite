import json
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query

from backend import audit_family, history, sampling
from backend.core import Tenant
from backend.engines.coverage import threshold
from backend.math_engine import costs, coverage, verdict
from backend.responses import Created, Receipt, Recorded
from backend.schemas import Event, Job

router = APIRouter(tags=["Missions"])


def require_grant(ctx, *allowed):
    if not set(allowed).intersection(ctx.grants):
        raise HTTPException(403, "module_forbidden")


@router.post("/jobs")
def create_job(spec: Job, ctx: Tenant) -> Created:
    if spec.expected_sources:
        require_grant(ctx, "contracts", "economics")
        count = ctx.sql(
            """SELECT count(*) FROM api_keys WHERE org=:org AND role='observer'
            AND NOT revoked AND id=ANY(:ids) AND modules && ARRAY['economics','contracts']::text[]""",
            ids=spec.expected_sources,
        ).scalar_one()
        if count != len(spec.expected_sources):
            raise HTTPException(422, "invalid_sources")
    return ctx.create(
        "job",
        spec.model_dump()
        | {
            "policy": 3,
            "managed_by": sorted({"coverage", "contracts", "economics"}.intersection(ctx.grants)),
        },
    )


def evidence(ctx, jid):
    return ctx.sql(
        """SELECT ordinal, source, role, id, body FROM events
                    WHERE org=:org AND job=:job
                    ORDER BY ordinal NULLS FIRST,received_at,source,id""",
        job=jid,
    ).mappings()


def project(ctx, job):
    body = job["body"]
    if "snapshot" in body:
        return body["snapshot"]
    return reconstruct(job, evidence(ctx, job["id"]))


def projections(ctx, jobs):
    """`project` for several missions with one read of the journal instead of one per mission."""
    pending = {job["id"]: [] for job in jobs if "snapshot" not in job["body"]}
    if pending:
        for row in ctx.sql(
            """SELECT job, ordinal, source, role, id, body FROM events
                        WHERE org=:org AND job=ANY(:jobs)
                        ORDER BY job,ordinal NULLS FIRST,received_at,source,id""",
            jobs=list(pending),
        ).mappings():
            pending[row["job"]].append(row)
    return [
        reconstruct(job, pending[job["id"]]) if job["id"] in pending else job["body"]["snapshot"]
        for job in jobs
    ]


def reconstruct(job, rows):
    body = job["body"]
    legacy = body.get("policy", 1) < 3
    expected = body.get("expected_sources", [])
    finalized = set()
    ordinal = None
    batches = []
    charges = []
    reviewed = False
    observed = set()
    for row in rows:
        ordinal = row["ordinal"]
        role, payload = row["role"], row["body"]["data"]
        if role == "reviewer":
            reviewed = payload["review"]
        elif role == "observer":
            if body.get("policy", 1) == 1:
                if payload["items"]:
                    reviewed = False
            else:
                for item in payload["items"]:
                    if item["status"] != "success" or not item.get("sha256"):
                        continue
                    proof = (item["item"], item.get("format"), item["sha256"])
                    if proof not in observed:
                        observed.add(proof)
                        reviewed = False
            if not legacy and expected:
                if (payload["charges"] or payload.get("reconciliation")) and (
                    row["source"] not in expected or row["source"] in finalized
                ):
                    raise ValueError("ledger_source_closed")
                charges.extend(
                    c | {"charge_id": (row["source"], c["charge_id"])} for c in payload["charges"]
                )
                if payload.get("reconciliation"):
                    finalized.add(row["source"])
            else:
                charges.extend(payload["charges"])
        batches.append((role, payload["items"]))
    result = {
        "coverage": coverage(body["items"], batches, critical=body.get("critical"), legacy=legacy),
        "costs": costs(charges, legacy=legacy, expected=expected, finalized=finalized),
        "reviewed": reviewed,
    }
    if not legacy:
        result["ordinal"] = ordinal
        result["finalized_sources"] = sorted(finalized)
        if expected:
            result["costs"]["settled"] = result["costs"]["ledger_complete"]
    return result


def check_contract(ctx, job, projection):
    body = job["body"]
    if "sealed_report" in body:
        return body["sealed_report"]
    return evaluate(ctx, job, projection)


def evaluate(ctx, job, projection):
    body = job["body"]
    rules = body["contract"]
    cov = projection["coverage"]
    bill = projection["costs"]
    end = (
        datetime.fromisoformat(body["closed_at"])
        if "closed_at" in body
        else ctx.sql("SELECT clock_timestamp()").scalar_one()
    )
    statistical = "certification" in rules
    violations = verdict(
        {k: v for k, v in rules.items() if k != "certification"},
        done=cov["done_weight"],
        total=cov["total_weight"],
        elapsed=end - job["created_at"],
        bill=bill["billed_micros"] if body.get("expected_sources") else bill["total_micros"],
        settled=bill["settled"],
        reviewed=projection["reviewed"],
        formats=set(cov["formats"]),
        critical_missing=cov.get("critical_missing", ()),
    )
    modern = body.get("policy", 1) >= 3
    if statistical:
        # Coverage is certified by the sample audit, never by the exhaustive threshold.
        violations = [v for v in violations if v != "coverage"]
        audit = sampling.state(body, cov)
        if audit["state"] == "refuted":
            violations.append("sample_audit_refuted")
        elif audit["state"] not in ("certified", "proved"):
            violations.append("sample_audit_incomplete")
    if modern and cov["conflict_count"]:
        violations.append("evidence_conflict")
    if "closed_at" not in body:
        violations.append("job_open")
    report = {
        "job_id": job["id"],
        "valid": not violations,
        "violations": violations,
        "rules": rules,
    }
    if modern:
        report["threshold_state"] = threshold(cov, rules["minimum_coverage"])
    if statistical:
        report["certification"] = audit
    if "critical" in body:
        if "closed_at" in body:
            report["decision"] = "reject" if violations else "accept"
        else:
            irreversible = "deadline" in violations or (bill["settled"] and "cost" in violations)
            if modern:
                # Contradictory evidence can change either coverage bound until closure.
                irreversible = "deadline" in violations or (
                    rules.get("maximum_cost_micros") is not None
                    and bill["billed_micros"] > rules["maximum_cost_micros"]
                )
            report["decision"] = "reject" if irreversible else "unknown"
    return report


def receipt(ctx, job, p=None):
    body = job["body"]
    p = project(ctx, job) if p is None else p
    closed = "closed_at" in body
    data = {
        "id": job["id"],
        "name": body["name"],
        "created_at": job["created_at"],
        "closed_at": body.get("closed_at"),
        "status": "closed" if closed else "open",
    }
    if "coverage" in ctx.grants:
        cov = p["coverage"]
        data.update(
            {
                k: v
                for k, v in cov.items()
                if k
                not in {
                    "missing",
                    "critical_missing",
                    "failed_items",
                    "overclaimed_items",
                    "conflicts",
                    "impossible_items",
                }
            }
        )
        if "critical_missing" in cov:
            data["critical_missing_count"] = len(cov["critical_missing"])
        if closed:
            data["status"] = "incomplete" if cov["missing"] else "complete"
    if "economics" in ctx.grants:
        data["costs"] = p["costs"]
    if "contracts" in ctx.grants and "contract" in body:
        data["contract"] = check_contract(ctx, job, p)
    return data


@router.get("/jobs")
def list_jobs(
    ctx: Tenant, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=2**63 - 1)
) -> list[Receipt]:
    jobs = list(ctx.list("job", limit, offset))
    return [receipt(ctx, *pair) for pair in zip(jobs, projections(ctx, jobs), strict=True)]


@router.post("/jobs/{id}/close")
def close_job(id: str, ctx: Tenant) -> Receipt:
    job = ctx.get("job", id, lock=True)
    body = job["body"]
    if not set(body.get("managed_by", [])).issubset(ctx.grants) or (
        "contract" in body and "contracts" not in ctx.grants
    ):
        raise HTTPException(403, "insufficient_grants_for_closure")
    if history.state(body) == history.State.OPEN:
        rows = list(evidence(ctx, id))
        body["snapshot"] = reconstruct(job, rows)
        body["closed_at"] = ctx.sql("SELECT clock_timestamp()").scalar_one().isoformat()
        if "contract" in body:
            body["sealed_report"] = evaluate(ctx, job, body["snapshot"])
        body["seal"] = history.fingerprint(job, rows, body["snapshot"], body.get("sealed_report"))
        ctx.save(job, body)
    return receipt(ctx, job)


@router.get("/jobs/{id}/replay")
def replay(id: str, ctx: Tenant) -> history.Replay:
    """Compare the original decision and journal against an independent reconstruction."""
    ctx.allow("manager")
    job = ctx.get("job", id)
    body = job["body"]
    if not set(body.get("managed_by", [])).issubset(ctx.grants) or (
        "contract" in body and "contracts" not in ctx.grants
    ):
        raise HTTPException(403, "insufficient_grants_for_replay")
    if history.state(body) == history.State.OPEN:
        raise HTTPException(409, "job_open")
    seal = body.get("seal")
    if not seal or seal["rules_version"] != history.version(body):
        raise HTTPException(409, "rules_version_unavailable")
    rows = list(evidence(ctx, id))
    projection = reconstruct(job, rows)
    decision = evaluate(ctx, job, projection) if "contract" in body else None
    parts = {
        "snapshot_matches": projection == body.get("snapshot"),
        "decision_matches": decision == body.get("sealed_report"),
        "digest_matches": history.fingerprint(job, rows, projection, decision) == seal,
    }
    return {**seal, "matches": all(parts.values()), **parts}


def guard_fixed_labels(ctx, event, body):
    """The job lock serializes draws and observations. A sample label cannot be repaired."""
    critical = set(body["critical"])
    incoming = {}
    for item in event.data.items:
        if item.item in critical or item.status == "skipped":
            continue
        label = (item.sha256, item.format or "unknown") if item.status == "success" else False
        if incoming.setdefault(item.item, label) != label:
            raise HTTPException(409, "audit_label_fixed")
    if not incoming:
        return
    # Compare against every observer, including observations recorded before the freeze.
    # This runs after the idempotency check and rolls back the entire batch on a mismatch.
    rows = ctx.sql(
        """SELECT item->>'item',item->>'status',item->>'sha256',item->>'format'
        FROM events e CROSS JOIN LATERAL jsonb_array_elements(e.body->'data'->'items') item
        WHERE e.org=:org AND e.job=:job AND e.role='observer'
        AND NOT (e.source=:source AND e.id=:eid)
        AND item->>'item'=ANY(:keys) AND item->>'status'<>'skipped'""",
        job=event.job_id,
        eid=event.event_id,
        keys=list(incoming),
    )
    for key, status, sha, fmt in rows:
        prior = (sha, fmt or "unknown") if status == "success" else False
        if incoming[key] != prior:
            raise HTTPException(409, "audit_label_fixed")


@router.post("/events")
def record(event: Event, ctx: Tenant) -> Recorded:
    data = event.data
    if data.review is not None:
        ctx.allow("reviewer")
        require_grant(ctx, "contracts")
    if data.charges or data.reconciliation:
        ctx.allow("observer")
        require_grant(ctx, "economics", "contracts")
    if data.items:
        ctx.allow("observer", "agent")
        require_grant(ctx, "coverage", "contracts")
        if ctx.role == "observer" and any(
            i.status == "success" and not i.sha256 for i in data.items
        ):
            raise HTTPException(422, "missing_artifact_digest")
    job = ctx.get("job", event.job_id, lock=True)
    body = job["body"]
    raw = event.model_dump(mode="json")
    if raw["scope"] != body.get("scope"):
        raise HTTPException(409, "scope_mismatch")
    if raw["scope"] is None:
        raw.pop("scope")
    if not data.review_digest:
        raw["data"].pop("review_digest")
    if not data.reconciliation:
        raw["data"].pop("reconciliation")
    for item in raw["data"]["items"]:
        if item["attempt"] is None:
            item.pop("attempt")
        if item["status"] == "impossible_for_epoch":
            ctx.allow("observer")
            if body.get("policy", 1) < 3:
                raise HTTPException(422, "unsupported_evidence_version")
    if data.reconciliation and not body.get("expected_sources"):
        raise HTTPException(409, "sources_not_configured")
    result = ctx.sql(
        """INSERT INTO events(org,source,role,job,id,body)
        VALUES(:org,:source,:role,:job,:eid,cast(:body AS jsonb)) ON CONFLICT DO NOTHING""",
        job=event.job_id,
        role=ctx.role,
        eid=event.event_id,
        body=json.dumps(raw),
    )
    if not result.rowcount:
        prior = ctx.sql(
            "SELECT body FROM events WHERE org=:org AND source=:source AND job=:job AND id=:eid",
            job=event.job_id,
            eid=event.event_id,
        ).scalar_one()
        if prior != raw:
            raise HTTPException(409, "idempotency_conflict")
        return {"duplicate": True}
    history.require_open(body)
    if ctx.role == "observer" and data.items:
        audit_family.check_evidence(body, data.items)
    if "audit" in body:
        if ctx.role == "agent":
            raise HTTPException(409, "audit_started")
        if ctx.role == "observer" and data.items:
            guard_fixed_labels(ctx, event, body)
    if (
        data.review is not None
        and (body.get("scope") or data.review_digest)
        and (
            body.get("policy", 1) < 3
            or data.review_digest != history.review_target(job, evidence(ctx, event.job_id))
        )
    ):
        raise HTTPException(409, "review_target_mismatch")
    if any(i.item not in body["items"] for i in data.items):
        raise HTTPException(422, "unexpected_item")
    if data.charges or data.reconciliation:
        try:
            reconstruct(job, evidence(ctx, event.job_id))
        except ValueError as exc:
            code = (
                "ledger_source_closed" if str(exc) == "ledger_source_closed" else "charge_conflict"
            )
            raise HTTPException(409, code) from exc
        if data.reconciliation:
            own = [
                c
                for r in evidence(ctx, event.job_id)
                if r["source"] == ctx.source
                for c in r["body"]["data"]["charges"]
            ]
            if own and not costs(own)["known_charges_settled"]:
                raise HTTPException(409, "unsettled_source")
    return {"duplicate": False}
