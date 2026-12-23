"""Frozen Pulse mission family and read-only adaptive qualification advice."""

from fractions import Fraction
from typing import Any

from fastapi import APIRouter, HTTPException

from backend.core import Tenant
from backend.engines import pulse_mission as engine
from backend.engines.pulse_trial import cell_outcomes
from backend.modules.certification import digest
from backend.modules.pulse import KIND as SESSION
from backend.modules.pulse import journal_revocations, pending_revocations, time_us
from backend.modules.pulse_trial import KIND as TRIAL
from backend.schemas import Digest

router = APIRouter(prefix="/audit/pulse/missions", tags=["Audit"])
KIND = "pulse_mission_v1"


@router.post("")
def freeze(spec: engine.Mission, ctx: Tenant) -> dict[str, Any]:
    """Freeze the required trial cells before any of their sessions attach."""
    ctx.allow("manager")
    ident = digest([KIND, ctx.org, ctx.source, spec.request_id])
    plan = spec.model_dump()
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token=KIND + ident)
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id", kind=KIND, id=ident
    ).scalar_one_or_none()
    if previous:
        if previous["plan"] != plan:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return previous["receipt"]
    trials = {
        trial_id: ctx.get(TRIAL, trial_id, lock=True)["body"]
        for trial_id in sorted({r.trial_id for r in spec.requirements.values()})
    }
    if any(t["sessions"] for t in trials.values()):
        raise HTTPException(409, "trial_already_started")
    bindings = {}
    risk = Fraction(0)
    for name, r in spec.requirements.items():
        trial = trials[r.trial_id]
        if r.arm not in trial["arms"] or r.stratum not in trial["strata"]:
            raise HTTPException(422, "unknown_trial_cell")
        if r.require_verified and (trial["criterion_sha256"] is None or trial["allow_solo"]):
            raise HTTPException(422, "verified_trial_required")
        alpha = engine.cell_risk(trial)
        risk += alpha
        bindings[name] = {
            "trial_plan_sha256": trial["receipt"]["plan_sha256"],
            "capability": trial["capability"],
            "model_revision": trial["arms"][r.arm],
            "protocol_sha256": trial["protocol_sha256"],
            "criterion_sha256": trial["criterion_sha256"],
            "risk_ppm": str(alpha),
        }
    if risk > spec.risk_ppm:
        raise HTTPException(422, "mission_risk_budget_exceeded")
    receipt = {
        "id": ident,
        "plan_sha256": digest([plan, bindings]),
        "frozen_at_us": time_us(ctx),
        "risk_used_ppm": str(risk),
        "can_execute": False,
    }
    ctx.create(KIND, {"plan": plan, "bindings": bindings, "receipt": receipt}, id=ident)
    return receipt


@router.get("/{id}")
def status(id: Digest, ctx: Tenant) -> dict[str, Any]:
    """Evaluate frozen cells and advise whether to stop or request another unit."""
    ctx.allow("manager")
    data = ctx.get(KIND, id)["body"]
    spec = engine.Mission.model_validate(data["plan"])
    trials = {
        trial_id: ctx.get(TRIAL, trial_id)["body"]
        for trial_id in sorted({r.trial_id for r in spec.requirements.values()})
    }
    now = time_us(ctx)
    session_cache = {}

    def read_session(session_id):
        if session_id not in session_cache:
            session = ctx.get(SESSION, session_id)["body"]
            if session.get("verify"):
                # Apply current Verify revocations to this view without rewriting
                # sessions or holding multiple session locks in a read of a mission.
                found = pending_revocations(ctx, session)
                if found:
                    journal_revocations(ctx, session, found)
            session_cache[session_id] = session
        return session_cache[session_id]

    cells = {}
    risk = Fraction(0)
    for name, r in sorted(spec.requirements.items()):
        trial = trials[r.trial_id]
        binding = data["bindings"][name]
        if binding["trial_plan_sha256"] != trial["receipt"]["plan_sha256"] or any(
            j["attached_at_us"] < data["receipt"]["frozen_at_us"] for j in trial["sessions"]
        ):
            raise HTTPException(409, "mission_trial_changed")
        alpha = engine.cell_risk(trial)
        risk += alpha
        if str(alpha) != binding["risk_ppm"]:
            raise HTTPException(409, "mission_risk_changed")
        outcomes = cell_outcomes(trial, r.arm, r.stratum, now, read_session)
        cells[name] = engine.measure(outcomes, alpha, trial["units_per_stratum"]) | binding
    result = engine.evaluate_mission(spec, cells, risk)
    return result | data["receipt"] | {"evaluated_at_us": now}
