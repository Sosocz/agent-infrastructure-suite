"""Resolve workspace identities, capabilities and lease lineage from current authority."""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field

from backend.core import Tenant
from backend.modules import sync
from backend.modules.sync import Key, Name, now
from backend.schemas import Input

router = APIRouter()


@router.get("/sync/{workspace}/resolve/{name}", tags=["Sync"])
def resolve_agent(workspace: Key, name: Name, ctx: Tenant) -> dict[str, Any]:
    directory = ctx.get("sync_workspace", workspace)
    data = directory["body"]
    if ctx.source not in data["members"]:
        raise HTTPException(404, "not_found")
    target = data.get("agent_names", {}).get(name)
    if target not in data["members"]:
        raise HTTPException(404, "not_found")
    active = ctx.sql(
        "SELECT 1 FROM api_keys WHERE org=:org AND id=:target AND NOT revoked "
        "AND role IN ('manager','agent','reviewer','reader') AND 'sync'=ANY(modules)",
        target=target,
    ).first()
    if not active:
        raise HTTPException(404, "not_found")
    return {
        "workspace": workspace,
        "name": name,
        "member": target,
        "directory_revision": directory["version"],
        "observed_at": now(ctx),
        "cache_ttl_seconds": 0,
        "scope": "workspace_identity_only",
    }


@router.get("/sync/directory/agents/{name}", tags=["Sync"])
def find_agent(name: Name, ctx: Tenant) -> dict[str, Any]:
    """Every live agent known by this name in the workspaces the caller belongs to.

    Names are local to a workspace, so two workspaces may give one name to two agents: all are returned.
    Workspaces the caller is not a member of are neither searched nor counted.
    """
    row = ctx.sql(
        """SELECT statement_timestamp() AS ts, coalesce(jsonb_agg(jsonb_build_object(
                    'workspace', d.id, 'member', d.body->'agent_names'->>cast(:name AS text),
                    'directory_revision', d.version) ORDER BY d.id), '[]'::jsonb) AS found
           FROM (SELECT d.id, d.body, d.version FROM resources d
                 JOIN api_keys k ON k.org=d.org AND k.id=d.body->'agent_names'->>cast(:name AS text)
                 WHERE d.org=:org AND d.kind='sync_workspace' AND (d.body->'members') ? :source
                   AND (d.body->'members') ? k.id AND NOT k.revoked AND 'sync'=ANY(k.modules)
                   AND k.role IN ('manager','agent','reviewer','reader')
                 ORDER BY d.id LIMIT 101) d""",
        name=name,
    ).one()
    return {
        "name": name,
        "agents": row.found[:100],
        "truncated": len(row.found) > 100,
        "observed_at": row.ts,
        "cache_ttl_seconds": 0,
        "scope": "caller_workspaces_only",
        "can_execute": False,
    }


CATALOG = "sync_capability_v1"
Protocol = Literal["rest", "mcp", "python", "typescript"]
Version = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.+-]{0,63}$")]
Cost = Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]
Units = Annotated[int, Field(strict=True, ge=1, le=10**9)]


class Advertisement(Input):
    resource: sync.Path
    epoch: sync.Number
    capability: sync.Name
    version: Version
    protocol: Protocol
    unit_cost_micros: Cost
    max_units: Units


class Projection(Input):
    resources: list[sync.Path] = Field(min_length=1, max_length=64)


@router.post("/sync/{workspace}/capabilities", tags=["Sync"])
def register_capability(workspace: Key, spec: Advertisement, ctx: Tenant) -> dict[str, Any]:
    """Describe one capability per reservation epoch, using the current holder's key."""
    ctx.allow("agent", "manager")
    sync.member(ctx, workspace)
    row = sync.lock_reservations(ctx, workspace, [spec.resource], create=False)[0]
    lease = row["body"]
    clock = now(ctx)
    if (
        lease["owner"] != ctx.source
        or lease["epoch"] != spec.epoch
        or not lease["expires_at"]
        or datetime.fromisoformat(lease["expires_at"]) <= clock
    ):
        raise HTTPException(409, "reservation_lost")
    data = spec.model_dump() | {"workspace": workspace, "provider": ctx.source}
    old = (
        ctx.sql(
            "SELECT id,version,body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
            kind=CATALOG,
            id=row["id"],
        )
        .mappings()
        .one_or_none()
    )
    if old is None:
        ctx.create(CATALOG, data, id=row["id"])
    elif old["body"]["epoch"] == spec.epoch:
        if old["body"] != data:
            raise HTTPException(409, "capability_conflict")
        ctx.replay = True
    else:
        ctx.save(dict(old) | {"kind": CATALOG}, data)
    return data | {
        "lease_expires_at": lease["expires_at"],
        "can_execute": False,
    }


# Declared before the workspace route, whose pattern would also match this path.
@router.get("/sync/directory/capabilities/{capability}", tags=["Sync"])
def find_capability(
    capability: Name,
    ctx: Tenant,
    version: Version | None = None,
    protocol: Protocol | None = None,
    min_units: Annotated[int, Query(ge=1, le=10**9)] = 1,
    max_unit_cost_micros: Annotated[int, Query(ge=0, le=2**53 - 1)] = 2**53 - 1,
) -> dict[str, Any]:
    """The same ranking over every workspace the caller belongs to. Each offer names its workspace."""
    limits = (version, protocol, min_units, max_unit_cost_micros)
    return offers(ctx, capability, *limits) | {"scope": "caller_workspaces_only"}


@router.get("/sync/{workspace}/capabilities/{capability}", tags=["Sync"])
def resolve_capability(
    workspace: Key,
    capability: Name,
    ctx: Tenant,
    version: Version | None = None,
    protocol: Protocol | None = None,
    min_units: Annotated[int, Query(ge=1, le=10**9)] = 1,
    max_unit_cost_micros: Annotated[int, Query(ge=0, le=2**53 - 1)] = 2**53 - 1,
) -> dict[str, Any]:
    """Rank declared capacity by unit price inside the workspace at one live DB snapshot."""
    sync.member(ctx, workspace)
    limits = (version, protocol, min_units, max_unit_cost_micros)
    return {"workspace": workspace} | offers(ctx, capability, *limits, workspace=workspace)


def offers(ctx, capability, version, protocol, min_units, max_unit_cost_micros, workspace=None):
    # Two texts rather than one nullable filter, so that one workspace keeps its indexed plan.
    scope = "" if workspace is None else "AND offer.body->>'workspace'=:workspace"
    result = ctx.sql(
        """WITH observed AS MATERIALIZED (SELECT statement_timestamp() AS ts),
           ranked AS MATERIALIZED (
             SELECT offer.body || jsonb_build_object('lease_expires_at', lease.body->'expires_at')
                        AS entry, (offer.body->>'unit_cost_micros')::bigint AS price, offer.id AS offer_id
             FROM resources offer
             CROSS JOIN observed
             JOIN resources lease ON lease.org=offer.org AND lease.id=offer.id
                   AND lease.kind='sync_reservation'
             JOIN api_keys k ON k.org=offer.org AND k.id=offer.body->>'provider'
             JOIN resources directory ON directory.org=offer.org AND directory.kind='sync_workspace'
                   AND directory.id=offer.body->>'workspace'
             WHERE offer.org=:org AND offer.kind=:kind """
        + scope
        + """
               AND (directory.body->'members') ? k.id AND (directory.body->'members') ? :caller
               AND offer.body->>'capability'=:capability
               AND (CAST(:version AS text) IS NULL OR offer.body->>'version'=:version)
               AND (CAST(:protocol AS text) IS NULL OR offer.body->>'protocol'=:protocol)
               AND (offer.body->>'max_units')::bigint>=:min_units
               AND (offer.body->>'unit_cost_micros')::bigint<=:max_cost
               AND lease.body->'owner'=offer.body->'provider'
               AND lease.body->'epoch'=offer.body->'epoch'
               AND (lease.body->>'expires_at')::timestamptz>ts
               AND NOT k.revoked AND 'sync'=ANY(k.modules) AND k.role IN ('agent','manager')
             ORDER BY price, offer_id LIMIT 32
           ), activity AS (
             SELECT workspace, source, max(recorded_at) AS last_seen FROM sync_events
             WHERE org=:org AND (workspace, source) IN
               (SELECT entry->>'workspace', entry->>'provider' FROM ranked)
             GROUP BY workspace, source
           )
           SELECT ts, coalesce((SELECT jsonb_agg(entry || jsonb_build_object(
               'last_sync_activity', activity.last_seen,
               'stated_status', presence.body->>'status',
               'status_stated_at', presence.body->>'stated_at'
             ) ORDER BY price, offer_id) FROM ranked
             LEFT JOIN activity ON activity.source=ranked.entry->>'provider'
               AND activity.workspace=ranked.entry->>'workspace'
             LEFT JOIN resources presence ON presence.org=:org AND presence.kind='sync_presence'
               AND presence.id=(ranked.entry->>'workspace') || '.' || (ranked.entry->>'provider')
           ), '[]'::jsonb) AS providers FROM observed""",
        caller=ctx.source,
        **({} if workspace is None else {"workspace": workspace}),
        kind=CATALOG,
        capability=capability,
        version=version,
        protocol=protocol,
        min_units=min_units,
        max_cost=max_unit_cost_micros,
    ).one()
    return {
        "capability": capability,
        "providers": result.providers,
        "observed_at": result.ts,
        "availability": "live_reservation_only",
        "cache_ttl_seconds": 0,
        "can_execute": False,
    }


@router.post("/sync/{workspace}/reservation-flow", tags=["Sync"])
def reservation_flow(workspace: Key, spec: Projection, ctx: Tenant) -> dict[str, Any]:
    """Read the holder, epoch and deadline of active Sync leases without creating Flow state."""
    sync.member(ctx, workspace)
    names = list(dict.fromkeys(spec.resources))
    ids = [sync.resource_id(workspace, name) for name in names]
    result = ctx.sql(
        """WITH observed AS MATERIALIZED (SELECT statement_timestamp() AS ts)
           SELECT ts, coalesce((SELECT jsonb_agg(jsonb_build_object(
               'resource', lease.body->'resource', 'holder', lease.body->'owner',
               'epoch', lease.body->'epoch', 'lease_expires_at', lease.body->'expires_at'
                 ) ORDER BY array_position(cast(:ids AS text[]), lease.id))
             FROM resources lease
             JOIN api_keys k ON k.org=lease.org AND k.id=lease.body->>'owner'
             WHERE lease.org=:org AND lease.kind='sync_reservation'
               AND lease.id=ANY(cast(:ids AS text[]))
               AND (lease.body->>'expires_at')::timestamptz>ts
               AND NOT k.revoked AND 'sync'=ANY(k.modules) AND k.role IN ('agent','manager')
           ), '[]'::jsonb) AS flows
           FROM observed""",
        ids=ids,
    ).one()
    return {
        "workspace": workspace,
        "flows": result.flows,
        "observed_at": result.ts,
        "source": "sync_reservation",
        "can_execute": False,
        "cache_ttl_seconds": 0,
    }
