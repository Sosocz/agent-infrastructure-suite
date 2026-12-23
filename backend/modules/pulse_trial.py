"""Prospective Pulse trials: a protocol frozen before any cohort, then sealed Pulse sessions.

Each arm is a model revision. A session joins an arm only if it was registered after the
freeze, under the frozen protocol hash and capability, and holds no evidence yet: which
sessions count can never depend on their outcomes. Outcomes come from the existing Pulse
observers (and Verify bindings, revocations, TTL); this module reads them, never writes them.
"""

from math import nextafter
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import ConfigDict, Field, StrictBool, model_validator

from backend.core import Tenant
from backend.engines import pulse
from backend.engines import pulse_trial as engine
from backend.modules.assurance import Key
from backend.modules.certification import digest
from backend.modules.pulse import KIND as SESSION
from backend.modules.pulse import synced, time_us
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/audit/pulse/trials", tags=["Audit"])
KIND = "pulse_trial_v1"
POOL = "pulse_pool_v1"
MAX_SESSIONS = 256
Ppm = Annotated[int, Field(strict=True, ge=1, le=999_999)]


class TrialProtocol(Input):
    model_config = ConfigDict(str_strip_whitespace=False)
    request_id: Id
    capability: Id
    protocol_sha256: Digest
    arms: dict[Id, Id] = Field(min_length=2, max_length=16, description="arm -> model revision")
    baseline: Id
    strata: dict[Id, Annotated[int, Field(strict=True, ge=1, le=1_000_000)]] = Field(
        min_length=1, max_length=64, description="stratum -> weight in the target task mix"
    )
    target_ppm: Ppm
    retire_below_ppm: Ppm
    risk_ppm: Annotated[int, Field(strict=True, ge=1, le=500_000)]
    units_per_stratum: Annotated[int, Field(strict=True, ge=1, le=10_000)]
    # Every arm is measured the same way: same Verify rule (or declared outcomes when null),
    # same maturation window and evidence lifetime, and no solo observation unless frozen.
    criterion_sha256: Digest | None
    ttl_seconds: Annotated[int, Field(strict=True, ge=1, le=31_536_000)]
    wait_seconds: Annotated[int, Field(strict=True, ge=0, le=31_536_000)]
    allow_solo: StrictBool = False

    @model_validator(mode="after")
    def coherent(self):
        if self.baseline not in self.arms:
            raise ValueError("baseline_not_an_arm")
        if len(set(self.arms.values())) != len(self.arms):
            raise ValueError("duplicate_model_revision")
        if self.retire_below_ppm > self.target_ppm:
            raise ValueError("retire_threshold_above_target")
        return self


class Attach(Input):
    session_id: Digest


def protocol_of(data):
    return {
        "baseline": data["baseline"],
        "candidates": sorted(a for a in data["arms"] if a != data["baseline"]),
        "strata": data["strata"],
        "target_ppm": data["target_ppm"],
        "retire_below_ppm": data["retire_below_ppm"],
        "risk_ppm": data["risk_ppm"],
        "units_per_stratum": data["units_per_stratum"],
    }


@router.post("")
def freeze(spec: TrialProtocol, ctx: Tenant) -> dict[str, Any]:
    """Freeze the protocol. Its digest is the reference every later session must carry."""
    ctx.allow("manager")
    ident = digest([KIND, ctx.org, ctx.source, spec.request_id])
    plan = spec.model_dump()
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token=KIND + ident)
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id", kind=KIND, id=ident
    ).scalar_one_or_none()
    if previous:
        if previous["receipt"]["plan_sha256"] != digest(plan):
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return previous["receipt"]
    receipt = {"id": ident, "plan_sha256": digest(plan), "frozen_at_us": time_us(ctx)}
    ctx.create(KIND, plan | {"receipt": receipt, "sessions": []}, id=ident)
    return receipt


@router.post("/{trial_id}/sessions")
def attach(trial_id: Digest, spec: Attach, ctx: Tenant) -> dict[str, Any]:
    """Add a sealed Pulse session to the arm of its model revision, before any evidence."""
    ctx.allow("manager")
    row = ctx.get(KIND, trial_id, lock=True)
    trial = row["body"]
    for joined in trial["sessions"]:
        if joined["session_id"] == spec.session_id:
            ctx.replay = True
            return joined
    session = ctx.get(SESSION, spec.session_id, lock=True)["body"]
    if session["receipt"]["registered_at_us"] < trial["receipt"]["frozen_at_us"]:
        raise HTTPException(422, "session_before_freeze")
    if session["capability"] != trial["capability"]:
        raise HTTPException(422, "capability_mismatch")
    if session["protocol_sha256"] != trial["protocol_sha256"]:
        raise HTTPException(422, "protocol_mismatch")
    binding = session.get("verify")
    if (binding or {}).get("criterion_sha256") != trial["criterion_sha256"]:
        raise HTTPException(422, "evidence_rule_mismatch")
    if (session["ttl_seconds"], session["wait_seconds"]) != (
        trial["ttl_seconds"],
        trial["wait_seconds"],
    ):
        raise HTTPException(422, "maturation_mismatch")
    if session.get("solo") and not trial["allow_solo"]:
        raise HTTPException(422, "solo_not_allowed")
    arm = next((a for a, rev in trial["arms"].items() if rev == session["model_revision"]), None)
    if arm is None:
        raise HTTPException(422, "model_revision_not_an_arm")
    strata = session.get("strata")
    if not strata or not set(strata.values()) <= trial["strata"].keys():
        raise HTTPException(422, "strata_outside_protocol")
    if session["events"]:
        raise HTTPException(409, "session_has_evidence")
    if len(trial["sessions"]) >= MAX_SESSIONS:
        raise HTTPException(409, "trial_full")
    record = {
        "session_id": spec.session_id,
        "arm": arm,
        "seq": len(trial["sessions"]) + 1,
        "attached_at_us": time_us(ctx),
    }
    trial["sessions"].append(record)
    ctx.save(row, trial)
    return record


@router.get("/{trial_id}/evaluation")
def evaluation(trial_id: Digest, ctx: Tenant, as_of_us: int | None = None) -> dict[str, Any]:
    """Fixed-design bounds and an advisory decision. Never switches a model."""
    ctx.allow("manager")
    trial = ctx.get(KIND, trial_id)["body"]
    now = time_us(ctx)
    if as_of_us is not None:
        if as_of_us > now:
            raise HTTPException(422, "as_of_in_future")
        now = as_of_us
    arms = {a: {s: [] for s in trial["strata"]} for a in trial["arms"]}
    counted = []
    for joined in trial["sessions"]:  # frozen order: attachment, then item id
        if joined["attached_at_us"] > now:
            continue
        data = synced(ctx, joined["session_id"])
        current, revoked = pulse.view(data, now)
        for item in sorted(data["items"]):
            event = current.get(item)
            state = pulse.state_of(event, revoked, now) if event else "pending"
            arms[joined["arm"]][data["strata"][item]].append(state)
        counted.append(joined["session_id"])
    result = engine.evaluate(protocol_of(trial), arms)
    return result | {
        "trial_id": trial_id,
        "plan_sha256": trial["receipt"]["plan_sha256"],
        "evaluated_at_us": now,
        "sessions": counted,
    }


@router.get("/{trial_id}/monitor")
def monitor(trial_id: Digest, arm: Id, stratum: Id, ctx: Tenant) -> dict[str, Any]:
    """Monitor one frozen cell at arbitrary looks, without changing fixed-design decisions."""
    ctx.allow("manager")
    trial = ctx.get(KIND, trial_id)["body"]
    if arm not in trial["arms"] or stratum not in trial["strata"]:
        raise HTTPException(422, "unknown_trial_cell")
    now = time_us(ctx)
    horizon = trial["units_per_stratum"]
    outcomes = []
    for joined in trial["sessions"]:
        if joined["arm"] != arm or joined["attached_at_us"] > now:
            continue
        data = synced(ctx, joined["session_id"])
        current, revoked = pulse.view(data, now)
        for item in sorted(data["items"]):
            if data["strata"][item] != stratum:
                continue
            event = current.get(item)
            outcomes.append(pulse.state_of(event, revoked, now) if event else "pending")
            if len(outcomes) == horizon:
                break
        if len(outcomes) == horizon:
            break
    # Allocate the monitor's risk across all cells and both families of tests.
    divisor = 2 * len(trial["arms"]) * len(trial["strata"])
    # Round the allocated risk down so binary division cannot exceed the protocol budget.
    alpha = nextafter(trial["risk_ppm"] / (engine.PPM * divisor), 0.0)
    n = len(outcomes)
    sure, failures = outcomes.count("success"), outcomes.count("failure")
    low, high = engine.anytime_interval(sure, n - failures, n, alpha)
    alarm = engine.drift_alarm(outcomes, trial["target_ppm"] / engine.PPM, alpha, horizon)
    return {
        "trial_id": trial_id,
        "arm": arm,
        "stratum": stratum,
        "units": n,
        "successes": sure,
        "failures": failures,
        "unknown": n - sure - failures,
        "lower_ppm": low,
        "upper_ppm": high,
        "first_drift_unit": alarm,
        "target_ppm": trial["target_ppm"],
        "horizon": horizon,
        "risk_ppm": trial["risk_ppm"],
        "risk_divisor": divisor,
        "plan_sha256": trial["receipt"]["plan_sha256"],
        "evaluated_at_us": now,
        "can_execute": False,
        "advisory_only": True,
        "assumption": "Frozen order, binary units with constant conditional success probability per cell. Drift null assumes at least target. Separate from fixed-design inference.",
    }


# Pooling between organizations. Consent is explicit, mutual and revocable: a partner's
# consent and counts are visible only while both sides name each other in the same pool
# (database policy, see migration 0011). Only counts per arm and
# stratum leave an organization; a revocation takes effect at the next read. Results already
# read cannot be recalled, and reads before and after a revocation reveal its difference.


class PoolConsent(Input):
    partners: list[Key] = Field(min_length=1, max_length=64)
    min_contributors: Annotated[int, Field(strict=True, ge=2, le=64)] = 3

    @model_validator(mode="after")
    def unique(self):
        if len(set(self.partners)) != len(self.partners):
            raise ValueError("duplicate_partner")
        return self


def pool_of(trial):
    """Same frozen protocol, same pool: the request id is the only field left out."""
    return digest([POOL, {k: trial[k] for k in TrialProtocol.model_fields if k != "request_id"}])


@router.post("/{trial_id}/pool")
def contribute(trial_id: Digest, spec: PoolConsent, ctx: Tenant) -> dict[str, Any]:
    """Consent to pool this trial's current fixed-design counts; replaces any earlier snapshot."""
    ctx.allow("manager")
    if ctx.org in spec.partners:
        raise HTTPException(422, "self_partner")
    trial = ctx.get(KIND, trial_id)["body"]
    pool = pool_of(trial)
    own = evaluation(trial_id, ctx)
    ctx.sql(
        """INSERT INTO pulse_pool_consents(org,pool,trial,min_contributors)
        VALUES (:org,:pool,:trial,:minimum)
        ON CONFLICT (org,pool) DO UPDATE SET trial=EXCLUDED.trial,
        min_contributors=EXCLUDED.min_contributors, consented_at=clock_timestamp(),
        revoked_at=NULL""",
        pool=pool,
        trial=trial_id,
        minimum=spec.min_contributors,
    )
    ctx.sql("DELETE FROM pulse_pool_partners WHERE org=:org AND pool=:pool", pool=pool)
    for partner in spec.partners:
        ctx.sql(
            "INSERT INTO pulse_pool_partners(org,pool,partner) VALUES (:org,:pool,:partner)",
            pool=pool,
            partner=partner,
        )
    ctx.sql("DELETE FROM pulse_pool_cells WHERE org=:org AND pool=:pool", pool=pool)
    cells = 0
    for arm, report in own["arms"].items():
        for stratum, cell in report["strata"].items():
            ctx.sql(
                """INSERT INTO pulse_pool_cells(org,pool,arm,stratum,units,successes,failures)
                VALUES (:org,:pool,:arm,:stratum,:units,:successes,:failures)""",
                pool=pool,
                arm=arm,
                stratum=stratum,
                units=cell["units"],
                successes=cell["successes"],
                failures=cell["failures"],
            )
            cells += 1
    return {
        "pool_id": pool,
        "trial_id": trial_id,
        "cells": cells,
        "snapshot_at_us": own["evaluated_at_us"],
        "complete": own["decision"] != "interim",
    }


@router.post("/{trial_id}/pool/revoke")
def revoke(trial_id: Digest, ctx: Tenant) -> dict[str, Any]:
    """Withdraw consent and delete this organization's pooled counts."""
    ctx.allow("manager")
    pool = pool_of(ctx.get(KIND, trial_id)["body"])
    done = ctx.sql(
        """UPDATE pulse_pool_consents SET revoked_at=clock_timestamp()
        WHERE org=:org AND pool=:pool AND revoked_at IS NULL RETURNING revoked_at""",
        pool=pool,
    ).scalar_one_or_none()
    if done is None:
        raise HTTPException(404, "no_active_consent")
    ctx.sql("DELETE FROM pulse_pool_partners WHERE org=:org AND pool=:pool", pool=pool)
    ctx.sql("DELETE FROM pulse_pool_cells WHERE org=:org AND pool=:pool", pool=pool)
    return {"pool_id": pool, "revoked_at": done.isoformat()}


@router.get("/{trial_id}/pool")
def pooled(trial_id: Digest, ctx: Tenant) -> dict[str, Any]:
    """Fixed-design bounds on the summed counts of mutually consenting organizations."""
    ctx.allow("manager")
    trial = ctx.get(KIND, trial_id)["body"]
    pool = pool_of(trial)
    # One statement, one snapshot: consents and counts cannot disagree under a concurrent
    # revocation. The database returns this organization's rows and mutual partners' only.
    rows = ctx.sql(
        """SELECT c.org, c.min_contributors, l.arm, l.stratum, l.units, l.successes, l.failures
        FROM pulse_pool_consents c
        LEFT JOIN pulse_pool_cells l ON l.org = c.org AND l.pool = c.pool
        WHERE c.pool=:pool AND c.revoked_at IS NULL""",
        pool=pool,
    ).all()
    minimum = {r.org: r.min_contributors for r in rows}
    if ctx.org not in minimum:
        raise HTTPException(409, "no_active_consent")
    members = set(minimum)
    # Each contributor sets the smallest group its counts may be summed into.
    while members and any(minimum[o] > len(members) for o in members):
        members = {o for o in members if minimum[o] <= len(members)}
    if ctx.org not in members:
        return {"pool_id": pool, "status": "insufficient_contributors", "can_execute": False}
    sums = {}
    for r in rows:
        if r.org in members and r.arm is not None:
            cell = sums.setdefault((r.arm, r.stratum), [0, 0, 0])
            cell[0] += r.units
            cell[1] += r.successes
            cell[2] += r.failures
    arms = {a: {s: [] for s in trial["strata"]} for a in trial["arms"]}
    for (arm, stratum), (units, successes, failures) in sums.items():
        if arm in arms and stratum in arms[arm]:
            unknown = units - successes - failures
            arms[arm][stratum] = (
                ["success"] * successes + ["failure"] * failures + ["unknown"] * unknown
            )
    protocol = protocol_of(trial) | {"units_per_stratum": trial["units_per_stratum"] * len(members)}
    result = engine.evaluate(protocol, arms)
    result["assumptions"] += [
        "common_success_probability_across_contributors",
        "contributors_observers_trusted_by_partners",
        "snapshot_counts_not_live",
    ]
    return result | {"pool_id": pool, "status": "pooled", "contributors": len(members)}
