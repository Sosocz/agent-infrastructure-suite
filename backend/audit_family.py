"""Optional R15 campaign accounting. Amounts are integer billionths of unit probability."""

import json
from decimal import Decimal
from typing import Annotated

from fastapi import HTTPException
from pydantic import Field

from backend.canonical import ascii_digest
from backend.schemas import Digest, Id, Input

SCALE = 10**9


class Campaign(Input):
    family: Id
    budget: Annotated[Decimal, Field(gt=0, le=1, decimal_places=9)]
    revision: Id
    criterion_sha256: Digest
    artifacts: dict[Id, Digest] = Field(min_length=1, max_length=100_000)


def units(amount):
    scaled = Decimal(amount) * SCALE
    if not scaled.is_finite() or scaled <= 0 or scaled != int(scaled):
        raise HTTPException(422, "invalid_risk_precision")
    return int(scaled)


def display(value):
    return format(Decimal(value).scaleb(-9), "f").rstrip("0").rstrip(".")


def bind(ctx, body, policy, campaign):
    if campaign.artifacts.keys() != body["items"].keys():
        raise HTTPException(422, "audit_manifest_mismatch")
    cap = units(campaign.budget)
    if units(policy["risk_limit"]) > cap:
        raise HTTPException(422, "risk_above_budget")
    # Same criterion and same immutable item hashes cannot acquire a fresh budget by
    # renaming a job, revision or family. More general semantic equivalence is unknown.
    payload = ["ais.audit.population.v1", campaign.criterion_sha256, campaign.artifacts]
    key = ascii_digest(payload)
    fixed = {
        "population_sha256": key,
        "revision": campaign.revision,
        "family": campaign.family,
        "budget": display(cap),
        "criterion_sha256": campaign.criterion_sha256,
    }
    # Separate unique constraints on the population and the family, in that order.
    # An exception rolls both inserts back together with the mission.
    for kind, identifier, initial in (
        ("audit_population", key, {"family": campaign.family}),
        ("audit_family", campaign.family, {"fixed": fixed, "spent": 0, "draws": 0}),
    ):
        ctx.sql(
            """INSERT INTO resources(org,kind,id,body) VALUES (:org,:kind,:id,cast(:body AS jsonb))
               ON CONFLICT DO NOTHING""",
            kind=kind,
            id=identifier,
            body=json.dumps(initial),
        )
        stored = ctx.get(kind, identifier)["body"]
        if any(stored[k] != v for k, v in initial.items() if k not in ("spent", "draws")):
            raise HTTPException(409, "audit_family_conflict")
    body["audit_manifest"] = campaign.artifacts
    policy["campaign"] = fixed


def charge(ctx, job):
    policy = job["body"]["contract"]["certification"]
    fixed = policy.get("campaign")
    if not fixed:
        return
    row = ctx.get("audit_family", fixed["family"], lock=True)
    state = row["body"]
    cost = units(policy["risk_limit"])
    if state["fixed"] != fixed:
        raise HTTPException(409, "audit_family_conflict")
    if state["spent"] + cost > units(fixed["budget"]):
        raise HTTPException(409, "risk_budget_exhausted")
    state["spent"] += cost
    state["draws"] += 1
    ctx.create(
        "audit_draw",
        {
            "family": fixed["family"],
            "number": state["draws"],
            "risk": policy["risk_limit"],
            "spent": display(state["spent"]),
        },
        id=job["id"],
    )
    ctx.save(row, state)


def status(ctx, body):
    fixed = body["contract"]["certification"].get("campaign")
    if not fixed:
        return {"risk_scope": "single_draw"}
    state = ctx.get("audit_family", fixed["family"])["body"]
    return {
        "risk_scope": "campaign",
        "campaign": {
            **fixed,
            "spent": display(state["spent"]),
            "remaining": display(units(fixed["budget"]) - state["spent"]),
            "draws": state["draws"],
        },
    }


def check_evidence(body, items):
    manifest = body.get("audit_manifest")
    if manifest is None:
        return
    for item in items:
        if "criteria_labels" in body and item.status == "skipped" and item.sha256 is None:
            continue
        if item.item not in manifest or (
            item.status != "skipped" and item.sha256 != manifest[item.item]
        ):
            raise HTTPException(409, "audit_artifact_mismatch")
