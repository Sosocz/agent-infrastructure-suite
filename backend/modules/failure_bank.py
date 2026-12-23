import json
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, StrictBool

from backend.core import Tenant
from backend.engines import failures, pulse_trial
from backend.responses import Created, Page
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/failures", tags=["FailureBank"])


@router.get("")
def list_failures(
    ctx: Tenant,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> Page:
    """Recorded failures, newest first."""
    return ctx.page("failure", limit, offset)


Label = Annotated[str, Field(min_length=1, max_length=512)]


Environment = Id | Annotated[dict[Id, Id], Field(min_length=1, max_length=64)]


class Compatibility(Input):
    method: Id
    keys: list[Id] = Field(min_length=1, max_length=64)


@router.post("/compatibility")
def set_policy(spec: Compatibility, ctx: Tenant) -> Created:
    if len(set(spec.keys)) != len(spec.keys):
        raise HTTPException(422, "duplicate_key")
    return ctx.create("compatibility", spec.model_dump(), id=spec.method)


def required(requested, keys):
    """What a candidate's environment must contain under a policy. No environment contains `false`."""
    if not isinstance(requested, dict) or not all(key in requested for key in keys):
        return False
    return {key: requested[key] for key in keys}


class Failure(Input):
    task: Label
    environment: Environment
    model: Id
    method: Id
    cause: Label


class Search(Input):
    query: Label
    method: Id | None = None
    environment: Environment
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 10


class Resolution(Input):
    method: Id
    sha256: Digest


@router.post("")
def add(spec: Failure, ctx: Tenant) -> Created:
    return ctx.create("failure", spec.model_dump())


@router.post("/{id}/resolution")
def resolve(id: str, spec: Resolution, ctx: Tenant) -> Created:
    ctx.allow("observer")
    case = ctx.get("failure", id, lock=True)
    if "resolution" in case["body"]:
        raise HTTPException(409, "already_resolved")
    ctx.save(case, case["body"] | {"resolution": spec.model_dump(), "attested_by": ctx.source})
    return {"id": id}


# Above this many cases, one search takes a processor core for a noticeable time.
LARGE_SEARCH = 20_000


def one_large_search(ctx):
    """An organization may hold one core with a large search, not all of them: the others get 429."""
    if ctx.sql(
        "SELECT pg_try_advisory_xact_lock(hashtextextended('failures/search/' || :org, 0))"
    ).scalar_one():
        return
    cases = ctx.sql(
        """SELECT count(*) FROM (SELECT 1 FROM resources WHERE org=:org AND kind='failure'
           LIMIT :large) AS cases""",
        large=LARGE_SEARCH,
    ).scalar_one()
    if cases >= LARGE_SEARCH:
        raise HTTPException(429, "rate_limited", headers={"Retry-After": "1"})


@router.post("/search")
def search(spec: Search, ctx: Tenant) -> list[dict[str, Any]]:
    one_large_search(ctx)
    policies = {
        row["id"]: required(spec.environment, row["body"]["keys"])
        for row in ctx.list("compatibility", None)
    }
    # PostgreSQL keeps the comparable cases, only their text comes here to be ranked.
    rows = ctx.sql(
        """SELECT id, body->>'task' AS task FROM resources
           WHERE org=:org AND kind='failure' AND body ? 'resolution'
             AND (CAST(:method AS text) IS NULL OR body->>'method'=:method)
             AND CASE WHEN CAST(:policies AS jsonb) ? (body->>'method')
                      THEN body->'environment' @> (CAST(:policies AS jsonb)->(body->>'method'))
                      ELSE body->'environment' = CAST(:env AS jsonb) END""",
        method=spec.method,
        policies=json.dumps(policies),
        env=json.dumps(spec.environment),
    )
    try:
        ranked = failures.rank(rows, spec.query, spec.limit)
    except ValueError as exc:
        raise HTTPException(422, "invalid_query") from exc
    found = ctx.sql(
        """SELECT id, body->'resolution' FROM resources
           WHERE org=:org AND kind='failure' AND id=ANY(:ids)""",
        ids=[match["id"] for match in ranked],
    )
    resolutions = {key: resolution for key, resolution in found}
    return [match | {"resolution": resolutions[match["id"]]} for match in ranked]


@router.get("/statistics")
def statistics(
    ctx: Tenant,
    environment: Id | None = None,
    method: Id | None = None,
    successes: int | None = Query(None, ge=0, le=10**12),
) -> dict[str, Any]:
    if successes is not None and not environment:
        raise HTTPException(422, "environment_required")
    rows = ctx.sql(
        """SELECT body->>'cause',body->>'method',count(*) FROM resources WHERE org=:org AND kind='failure'
                    AND (CAST(:method AS text) IS NULL OR body->>'method'=:method)
                    AND (CAST(:env AS text) IS NULL OR body->>'environment'=:env) GROUP BY 1,2""",
        env=environment,
        method=method,
    )
    counts = {}
    methods = set()
    for cause, method_name, count in rows:
        counts[cause] = counts.get(cause, 0) + count
        methods.add(method_name)
    if successes is not None and not method and len(methods) != 1:
        raise HTTPException(422, "method_required")
    n = sum(counts.values())
    risk = failures.risk(n, successes)
    return {
        "causes": counts,
        "successes_declared": successes,
        "risk": risk,
        "failure_risk": risk,
        "cause_frequency": {k: v / n for k, v in counts.items()},
    }


class Cohort(Input):
    method: Id
    task: Id
    model_version: Id
    tools_version: Id
    environment: Id
    protocol: Id
    period: Id
    success_rule: Id


class Observation(Input):
    cohort: Cohort
    attempt_id: Id
    failed: StrictBool


@router.post("/attempts")
def observe(spec: Observation, ctx: Tenant) -> dict[str, Any]:
    from backend.modules.certification import digest

    ctx.allow("observer")
    cohort = digest(spec.cohort.model_dump())
    key = digest([cohort, spec.attempt_id])
    body = spec.model_dump() | {"group": cohort, "source": ctx.source}
    try:
        ctx.create("trial", body, id=key)
    except HTTPException as exc:
        if exc.status_code != 409 or ctx.get("trial", key)["body"] != body:
            raise
        return {"cohort_id": cohort, "duplicate": True}
    return {"cohort_id": cohort, "duplicate": False}


@router.get("/cohorts/{id}")
def cohort_report(id: str, ctx: Tenant) -> dict[str, Any]:
    n, failed = ctx.sql(
        """SELECT count(*),count(*) FILTER(WHERE body->>'failed'='true')
        FROM resources WHERE org=:org AND kind='trial' AND body->>'group'=:group_id""",
        group_id=id,
    ).one()
    if not n:
        raise HTTPException(404, "cohort_not_found")
    return {
        "cohort_id": id,
        "risk": failures.risk(failed, n - failed),
        "wilson_95_scope": "approximate_fixed_sample_only",
        "anytime_95": failures.anytime_hoeffding(failed, n),
        # Guaranteed coverage, unlike Wilson, from the statistics engine shared with Pulse.
        "exact_95_ppm": pulse_trial.clopper_pearson(failed, n, 0.05),
        "exact_95_scope": "exact_fixed_sample_only",
        "anytime_exact_95_ppm": pulse_trial.anytime_interval(failed, failed, n, 0.05),
        "assumption": "one fixed IID Bernoulli cohort, complete observation of attempts",
    }
