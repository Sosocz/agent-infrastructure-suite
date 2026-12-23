"""Organization-local source discovery over the existing Knowledge validity registry.

Metadata describes capabilities and declared licensing. No source is contacted.
DCAT 3 and PROV-DM provide vocabulary references, without RDF conformance claims.
https://www.w3.org/TR/vocab-dcat-3/
https://www.w3.org/TR/prov-dm/
"""

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, model_validator

from backend.core import Tenant
from backend.modules.certification import digest
from backend.modules.expiration import clock, evaluate
from backend.schemas import Id, Input

router = APIRouter(prefix="/knowledge/catalog", tags=["Knowledge Expiration"])
KIND = "source_catalog_v1"


class Description(Input):
    source_id: Id
    source_version: Id
    capabilities: list[Id] = Field(min_length=1, max_length=32)
    media_type: Annotated[str, Field(min_length=1, max_length=128)]
    declared_license: Annotated[str, Field(min_length=1, max_length=256)]

    @model_validator(mode="after")
    def unique_capabilities(self):
        if len(set(self.capabilities)) != len(self.capabilities):
            raise ValueError("duplicate_capability")
        self.capabilities = sorted(self.capabilities)
        return self


@router.post("")
def register(spec: Description, ctx: Tenant) -> dict[str, Any]:
    ctx.allow("manager")
    source = ctx.get("source", spec.source_id, lock=True)
    validity = evaluate(source, clock(ctx), spec.source_version)
    if not validity["usable"]:
        raise HTTPException(409, "source_unusable")
    body = spec.model_dump()
    ident = digest([KIND, ctx.org, body])
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token=KIND + ident)
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
        kind=KIND,
        id=ident,
    ).scalar_one_or_none()
    if previous:
        ctx.replay = True
        return previous
    receipt = {"id": ident, **body}
    ctx.create(KIND, receipt, id=ident)
    return receipt


@router.get("")
def discover(
    ctx: Tenant,
    capability: Id | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> dict[str, Any]:
    ctx.allow("manager", "reader")
    rows = list(
        ctx.sql(
            """SELECT c.body AS description,s.id AS source_id,s.body AS source_body
           FROM resources c JOIN resources s
             ON s.org=c.org AND s.kind='source' AND s.id=c.body->>'source_id'
           WHERE c.org=:org AND c.kind=:kind
             AND (cast(:capability AS text) IS NULL
                  OR jsonb_exists(c.body->'capabilities',cast(:capability AS text)))
           ORDER BY c.id LIMIT :limit OFFSET :offset""",
            kind=KIND,
            capability=capability,
            limit=limit + 1,
            offset=offset,
        ).mappings()
    )
    at = clock(ctx)
    items = []
    for row in rows[:limit]:
        description = row["description"]
        validity = evaluate(
            {"id": row["source_id"], "body": row["source_body"]},
            at,
            description["source_version"],
        )
        items.append(description | {"validity": validity})
    return {
        "items": items,
        "has_more": len(rows) > limit,
        "limit": limit,
        "offset": offset,
        "evaluated_at": at.isoformat(),
        "scope": "organization_metadata_catalog",
        "can_execute": False,
    }
