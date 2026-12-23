"""Privacy budget of a dataset, spent by noisy releases and never refilled.

The true statistics are used once, in memory, and are neither stored nor hashed: a digest of a
small count could be reversed by trying values. A repeated request returns the first noisy
answer, because drawing again would let a caller average the noise away.
"""

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import Field

from backend.core import Tenant
from backend.engines import privacy as engine
from backend.modules.certification import digest
from backend.schemas import Id, Input

router = APIRouter(prefix="/datasets", tags=["Dataset Passport"])
LEDGER, RELEASE = "privacy_ledger", "privacy_release"
Rho = Annotated[int, Field(strict=True, ge=1, le=100 * engine.MICRO)]
DELTA = 1e-6


class Budget(Input):
    # Total zCDP loss in millionths, for one `unit` (a person, a household, an account).
    rho_micro: Rho
    unit: Id


class Release(Input):
    request_id: Id
    rho_micro: Rho
    # Square of the L2 distance by which one unit can move all the statistics together.
    sensitivity_squared: Annotated[int, Field(strict=True, ge=1, le=10**12)]
    statistics: dict[Id, Annotated[int, Field(strict=True, ge=-(10**15), le=10**15)]] = Field(
        min_length=1, max_length=256
    )


def view(id, body):
    return {
        "dataset": id,
        **body,
        "remaining_rho_micro": body["rho_micro"] - body["spent_rho_micro"],
        "guarantee": {
            "definition": "zCDP",
            "delta": DELTA,
            "epsilon_if_fully_spent": engine.epsilon(body["rho_micro"], DELTA),
            "epsilon_spent": engine.epsilon(body["spent_rho_micro"], DELTA),
        },
        "assumptions": [
            "sensitivity_is_declared_by_the_caller",
            "statistics_of_this_data_leave_only_through_this_ledger",
            "another_registration_of_the_same_data_has_its_own_budget",
        ],
        "can_execute": False,
    }


@router.post("/{id}/privacy")
def set_budget(id: Id, spec: Budget, ctx: Tenant) -> dict[str, Any]:
    """Open the budget. Afterwards it can only be lowered, never below what is spent."""
    ctx.allow("manager")
    ctx.get("dataset", id, lock=True)
    row = (
        ctx.sql(
            "SELECT * FROM resources WHERE org=:org AND kind=:kind AND id=:id FOR UPDATE",
            kind=LEDGER,
            id=id,
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        body = {**spec.model_dump(), "spent_rho_micro": 0, "releases": 0}
        ctx.create(LEDGER, body, id=id)
        return view(id, body)
    body = dict(row["body"])
    if spec.unit != body["unit"]:
        raise HTTPException(409, "privacy_unit_is_fixed")
    if not body["spent_rho_micro"] <= spec.rho_micro <= body["rho_micro"]:
        raise HTTPException(409, "budget_can_only_shrink_to_what_is_spent")
    if spec.rho_micro != body["rho_micro"]:
        body["rho_micro"] = spec.rho_micro
        ctx.save(row, body)
    return view(id, body)


@router.get("/{id}/privacy")
def budget(id: Id, ctx: Tenant) -> dict[str, Any]:
    """Loss already incurred and what remains."""
    ctx.allow("manager", "reader")
    return view(id, dict(ctx.get(LEDGER, id)["body"]))


@router.post("/{id}/privacy/releases")
def release(id: Id, spec: Release, ctx: Tenant) -> dict[str, Any]:
    """Publish statistics with noise and charge the ledger. Refused when the budget is short."""
    ctx.allow("manager")
    row = ctx.get(LEDGER, id, lock=True)
    key = digest([RELEASE, ctx.org, id, ctx.source, spec.request_id])
    terms = {
        "rho_micro": spec.rho_micro,
        "sensitivity_squared": spec.sensitivity_squared,
        "names": sorted(spec.statistics),
    }
    old = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id", kind=RELEASE, id=key
    ).scalar_one_or_none()
    if old is not None:
        if old["terms"] != terms:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return old["receipt"]
    body = dict(row["body"])
    if body["spent_rho_micro"] + spec.rho_micro > body["rho_micro"]:
        raise HTTPException(409, "privacy_budget_exhausted")
    body["spent_rho_micro"] += spec.rho_micro
    body["releases"] += 1
    ctx.save(row, body)
    receipt = {
        "id": key,
        "dataset": id,
        "statistics": engine.release(spec.statistics, spec.sensitivity_squared, spec.rho_micro),
        "noise": {
            "distribution": "discrete_gaussian",
            "half_width_95": engine.half_width_95(spec.sensitivity_squared, spec.rho_micro),
        },
        "charged_rho_micro": spec.rho_micro,
        "remaining_rho_micro": body["rho_micro"] - body["spent_rho_micro"],
        "can_execute": False,
    }
    ctx.create(RELEASE, {"terms": terms, "receipt": receipt}, id=key)
    return receipt
