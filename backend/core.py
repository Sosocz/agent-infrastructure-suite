"""Authentication, tenant-local transactions and versioned JSON documents."""

import hashlib
import json
import os
import re
import secrets
from dataclasses import dataclass
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Connection, create_engine, text

from backend import billing

engine = create_engine(os.environ["DATABASE_URL"], hide_parameters=True, pool_pre_ping=True)
modules_available = {
    "coverage",
    "economics",
    "contracts",
    "failures",
    "datasets",
    "experiments",
    "transfers",
    "knowledge",
}
roles = ("manager", "agent", "observer", "reviewer", "reader")
key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
# Console access: a member's session reads its organization's product data, read-only.
org_header = APIKeyHeader(name="X-AIS-Organization", auto_error=False)
bearer = HTTPBearer(auto_error=False)


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def issue(org, role, modules=None):
    grants = sorted(modules_available if modules is None else set(modules))
    if (
        not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", org)
        or role not in roles
        or not grants
        or not set(grants) <= set(billing.CAPABILITIES)
    ):
        raise ValueError("Invalid organization, role or module")
    key = "ais_" + secrets.token_urlsafe(32)
    kid = uuid4().hex
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO organizations(id) VALUES (:org) ON CONFLICT DO NOTHING"), {"org": org}
        )
        conn.execute(
            text(
                "INSERT INTO api_keys(digest,id,org,role,modules) VALUES (:hash,:kid,:org,:role,:modules)"
            ),
            {"hash": digest(key), "kid": kid, "org": org, "role": role, "modules": grants},
        )
    return kid, key


def revoke(kid):
    with engine.begin() as conn:
        return bool(
            conn.execute(
                text("UPDATE api_keys SET revoked=true WHERE id=:kid"), {"kid": kid}
            ).rowcount
        )


def known_credential(headers):
    """Cheap look at a credential before spending work on its request. Grants nothing."""
    key, token = headers.get("X-API-Key"), headers.get("Authorization", "").partition(" ")[2]
    statement, value = (
        ("SELECT 1 FROM api_keys WHERE digest=:d AND NOT revoked", key)
        if key
        else (
            "SELECT 1 FROM sessions WHERE digest=:d AND NOT revoked AND expires_at>clock_timestamp()",
            token,
        )
    )
    if not value:
        return False
    with engine.connect() as conn:
        return conn.execute(text(statement), {"d": digest(value)}).first() is not None


@dataclass
class Context:
    conn: Connection
    org: str
    source: str
    role: str
    grants: list[str]
    replay: bool = False
    job_kind: str = "job"

    def sql(self, statement, **args):
        return self.conn.execute(text(statement), {**args, "org": self.org, "source": self.source})

    def allow(self, *roles):
        if self.role not in roles:
            raise HTTPException(403, "role_forbidden")

    def get(self, kind, id, *, lock=False):
        if kind == "job":
            kind = self.job_kind
        row = (
            self.sql(
                "SELECT * FROM resources WHERE org=:org AND kind=:kind AND id=:id"
                + (" FOR UPDATE" if lock else ""),
                kind=kind,
                id=id,
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "not_found")
        return row

    def list(self, kind, limit=100, offset=0):
        return self.sql(
            """SELECT * FROM resources WHERE org=:org AND kind=:kind
               ORDER BY created_at DESC,id LIMIT :n OFFSET :off""",
            kind=kind,
            n=limit,
            off=offset,
        ).mappings()

    def page(self, kind, limit, offset, exclude=()):
        """Newest first. Summaries keep top-level scalar fields only, never large documents."""
        rows = list(self.list(kind, limit + 1, offset))
        items = [
            {
                "id": r["id"],
                "created_at": r["created_at"],
                "version": r["version"],
                "summary": {
                    k: v
                    for k, v in r["body"].items()
                    if k not in exclude and (v is None or type(v) in (str, int, bool))
                },
            }
            for r in rows[:limit]
        ]
        return {"items": items, "limit": limit, "offset": offset, "has_more": len(rows) > limit}

    def create(self, kind, body, id=None):
        if kind == "job":
            kind = self.job_kind
        id = id or uuid4().hex
        result = self.sql(
            """INSERT INTO resources(org,kind,id,body)
            VALUES (:org,:kind,:id,cast(:body AS jsonb)) ON CONFLICT DO NOTHING""",
            id=id,
            kind=kind,
            body=json.dumps(body, allow_nan=False),
        )
        if not result.rowcount:
            raise HTTPException(409, "already_exists")
        return {"id": id}

    def save(self, row, body):
        result = self.sql(
            """UPDATE resources SET body=cast(:body AS jsonb),version=version+1
            WHERE org=:org AND id=:id AND kind=:kind AND version=:version""",
            body=json.dumps(body, allow_nan=False),
            kind=row["kind"],
            id=row["id"],
            version=row["version"],
        )
        if not result.rowcount:
            raise HTTPException(409, "version_conflict")


CONSOLE_ACTIONS = {
    "/v1/jobs",
    "/v1/contracts",
    "/v1/contracts/missions",
    "/v1/jobs/{id}/close",
    "/v1/contracts/{id}/audit/start",
    "/v1/economics/budgets",
    "/v1/failures",
    "/v1/datasets/register",
    "/v1/experiments",
    "/v1/knowledge",
    "/v1/transfers/export",
    "/v1/transfers/import",
}


def console(request, token, org):
    """Session reads are free. Only explicitly opted-in management operations can write."""
    write = request.method != "GET"
    route = request.scope["route"].path
    if not route.startswith("/v1/"):
        route = "/v1" + route
    if route.startswith(
        (
            "/v1/sync",
            "/v1/verify/",
            "/v1/audit/",
            "/v1/capabilities",
            "/v1/independence/",
            "/v1/topology/",
        )
    ):
        raise HTTPException(403, "machine_key_required")
    if write and (
        request.method != "POST"
        or route not in CONSOLE_ACTIONS
        or request.headers.get("X-AIS-Console-Action") != "manager"
    ):
        raise HTTPException(403, "console_read_only")
    with engine.connect() as conn:
        row = conn.execute(
            text(
                """SELECT s.user_id, o.plan,m.role,u.email_verified_at FROM sessions s JOIN users u ON u.id=s.user_id
                   JOIN memberships m ON m.user_id = s.user_id AND m.org = :org
                   JOIN organizations o ON o.id = m.org
                   WHERE s.digest = :d AND NOT s.revoked AND s.expires_at > clock_timestamp()"""
            ),
            {"d": digest(token), "org": org},
        ).one_or_none()
        if row is None:
            raise HTTPException(401, "invalid_session_or_organization")
        parts = request.scope["path"].removeprefix(request.scope.get("root_path", "")).strip("/")
        module = parts.split("/")[1] if parts.count("/") else ""
        grants = billing.plan(row[1])["modules"]
        if module not in {"jobs", "events", *grants}:
            raise HTTPException(403, "module_forbidden")
        if write and (row[2] not in ("developer", "admin", "owner") or not row[3]):
            raise HTTPException(403, "console_read_only")
        ctx = Context(conn, org, row[0], "manager" if write else "reader", list(grants))
        ctx.sql("SELECT set_config('suite.org',:org,true)")
        if write:
            billing.precheck(ctx, module)
            if billing.admit(ctx):
                conn.commit()
                ctx.sql("SELECT set_config('suite.org',:org,true)")
                billing.precheck(ctx, module)
            if not ctx.sql("""SELECT 1 FROM memberships WHERE org=:org AND user_id=:source
                AND role IN ('developer','admin','owner') FOR SHARE""").first():
                raise HTTPException(403, "console_read_only")
        yield ctx
        if write:
            recorded_at = billing.meter(ctx, module)
            ctx.sql(
                "INSERT INTO console_log(org,actor,operation,created_at) VALUES(:org,:source,:op,:recorded_at)",
                op="POST " + route,
                recorded_at=recorded_at,
            )
            conn.commit()


def authorize(
    request: Request,
    key: str | None = Security(key_header),
    session: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)] = None,
    org: str | None = Security(org_header),
):
    if not key and session and org and session.credentials.startswith("ais_sess_"):
        yield from console(request, session.credentials, org)
        return
    if not key:
        raise HTTPException(401, "invalid_key")
    with engine.connect() as conn:
        row = (
            conn.execute(
                text("SELECT * FROM api_keys WHERE digest=:hash AND NOT revoked"),
                {"hash": digest(key)},
            )
            .mappings()
            .one_or_none()
        )
        if not row:
            raise HTTPException(401, "invalid_key")
        ctx = Context(conn, row["org"], row["id"], row["role"], row["modules"])
        ctx.sql("SELECT set_config('suite.org',:org,true)")
        route = request.scope["route"].path
        path = request.scope["path"].removeprefix(request.scope.get("root_path", ""))
        parts = path.strip("/").split("/")
        if len(parts) < 2 or parts[0] != "v1":
            raise HTTPException(403, "invalid_route")
        module = parts[1]
        if module == "capabilities" and request.method == "GET":
            plan = billing.plan(
                ctx.sql("SELECT plan FROM organizations WHERE id=:org").scalar_one()
            )
            ctx.grants = sorted(set(ctx.grants).intersection(plan["modules"]))
            if billing.admit(ctx):
                conn.commit()
            yield ctx
            return
        shared = module in {"jobs", "events"} and {
            "contracts",
            "coverage",
            "economics",
        }.intersection(ctx.grants)
        if module not in ctx.grants and not shared:
            raise HTTPException(403, "module_forbidden")
        if module in {"verify", "audit"}:
            ctx.allow("observer" if parts[-1] == "observe" else "manager")
        elif module == "sync":
            # Per-operation roles and workspace ACLs are enforced by the Sync router.
            ctx.allow("manager", "agent", "reviewer", "reader")
        elif (
            module == "datasets"
            and len(parts) >= 5
            and parts[3] == "secure-sums"
            and (request.method == "GET" or parts[-1] == "messages")
        ):
            # Participants hold agent keys: they answer rounds and cannot open or close them.
            ctx.allow("manager", "agent", *(["reader"] if request.method == "GET" else []))
        elif (
            module == "failures"
            and parts[-1] in {"resolution", "attempts"}
            and request.method == "POST"
        ):
            ctx.allow("observer")
        elif request.method == "GET" or (module, parts[-1]) in {
            ("failures", "search"),
            ("datasets", "verify"),
            ("datasets", "verify-block"),
            ("datasets", "fingerprint-stream"),
            ("transfers", "validate"),
        }:
            ctx.allow("manager", "reader")
        elif module != "events" and not (
            module in {"economics", "coverage"} and parts[2:] == ["events"]
        ):
            ctx.allow("manager")
        billing.precheck(
            ctx,
            module,
            defer_quota=module in {"sync", "verify", "audit", "independence", "topology"}
            and request.method == "POST",
        )
        if billing.admit(ctx):
            # Release admission locks before the potentially long product transaction.
            conn.commit()
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            billing.precheck(
                ctx,
                module,
                defer_quota=module in {"sync", "verify", "audit", "independence", "topology"}
                and request.method == "POST",
            )
        if (
            module in {"sync", "verify", "audit", "independence", "topology"}
            and not ctx.sql(
                "SELECT 1 FROM api_keys WHERE org=:org AND id=:source AND digest=:presented AND NOT revoked FOR SHARE",
                presented=digest(key),
            ).first()
        ):
            raise HTTPException(401, "invalid_key")
        yield ctx
        if ctx.replay:
            return
        # Metered at the end, in the same transaction: failed or refused requests roll back
        # their counters, and the counter row is locked only briefly.
        recorded_at = billing.meter(ctx, module)
        ctx.sql(
            "INSERT INTO usage_log(org,source,operation,created_at) VALUES(:org,:source,:op,:recorded_at)",
            op=request.method + " " + module + " " + route,
            recorded_at=recorded_at,
        )
        conn.commit()


Tenant = Annotated[Context, Depends(authorize, scope="function")]
