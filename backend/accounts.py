"""Self-service accounts for humans: signup, sessions, organizations, members, API keys, usage.

Humans authenticate with a session token (``Authorization: Bearer ais_sess_...``). Machines keep
using ``X-API-Key``. Both secrets are random and stored only as SHA-256 digests; passwords are
hashed with scrypt. Organization roles (owner, admin, developer, viewer) govern the account plane;
API key roles (manager, agent, observer, reviewer, reader) govern the product APIs.

One-time tokens (email verification, invitations) are returned in responses only when
``AIS_DEV_MODE=1``. Without a configured mailer, an operator verifies accounts with
``python -m backend.admin verify-email``. Delivery requires an explicitly configured adapter.
"""

import base64
import hashlib
import hmac
import os
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, NotRequired
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text
from typing_extensions import TypedDict

from backend import attestations, billing, mail
from backend.core import Context, digest, engine, roles

router = APIRouter(tags=["accounts"])
bearer = HTTPBearer(auto_error=False)
OrgRole = Literal["owner", "admin", "developer", "viewer"]
RANK = {"viewer": 0, "developer": 1, "admin": 2, "owner": 3}
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,253}\.[^@\s]{2,63}$")
LOCKOUT_ATTEMPTS, LOCKOUT_MINUTES = 10, 15
# OWASP password storage minimum for 16 MiB per attempt. Older hashes are renewed at login.
SCRYPT = {"n": 2**14, "r": 8, "p": 5}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Email = Annotated[str, Field(min_length=3, max_length=320)]
Password = Annotated[str, Field(min_length=12, max_length=256)]
Name = Annotated[str, Field(min_length=1, max_length=100)]


class Signup(Strict):
    email: Email
    password: Password
    organization: Name


class Login(Strict):
    email: Email
    password: Annotated[str, Field(min_length=1, max_length=256)]


class TokenBody(Strict):
    token: Annotated[str, Field(min_length=16, max_length=200)]


class PasswordChange(Strict):
    current_password: Annotated[str, Field(min_length=1, max_length=256)]
    new_password: Password


class NewOrg(Strict):
    name: Name


class Invite(Strict):
    email: Email
    role: OrgRole = "developer"


class RoleChange(Strict):
    role: OrgRole


class NewKey(Strict):
    name: Name
    role: Literal["manager", "agent", "observer", "reviewer", "reader"]
    modules: list[str] = Field(min_length=1, max_length=len(billing.CAPABILITIES))


class PlanChange(Strict):
    plan: Annotated[str, Field(min_length=1, max_length=40)]


class PlanSpec(TypedDict):
    credit_costs: NotRequired[dict[str, int]]
    label: str
    modules: list[str]
    requests_per_month: int | None
    hard_limit: bool
    max_api_keys: int
    self_service: bool
    monthly_price_micros: int | None
    price_per_1000_requests_micros: int | None


class UserOut(TypedDict):
    id: str
    email: str
    email_verified: bool


class OrgOut(TypedDict):
    id: str
    name: str | None
    role: OrgRole
    plan: str


class Delivery(TypedDict):
    delivery: Literal["returned_dev_mode", "operator_required", "queued"]
    token: NotRequired[str]


class SessionOut(TypedDict):
    session_token: str
    expires_at: str


class SignupOut(SessionOut):
    user: UserOut
    organization: OrgOut
    email_verification: Delivery


class Me(TypedDict):
    user: UserOut
    organizations: list[OrgOut]


class Done(TypedDict):
    ok: Literal[True]


class OrgDetail(TypedDict):
    id: str
    name: str | None
    plan: str
    created_at: datetime
    role: OrgRole
    limits: PlanSpec


class Member(TypedDict):
    user_id: str
    email: str
    role: OrgRole
    created_at: datetime


class RoleOut(TypedDict):
    user_id: str
    role: OrgRole


class Removed(TypedDict):
    removed: str


class InviteOut(TypedDict):
    organization: str
    email: str
    role: OrgRole
    invitation: Delivery


class Joined(TypedDict):
    organization: str
    role: OrgRole


class KeyInfo(TypedDict):
    id: str
    name: str | None
    role: str
    modules: list[str]
    created_at: datetime
    created_by: str | None
    revoked: bool
    revoked_at: datetime | None


class NewKeyOut(TypedDict):
    id: str
    name: str
    role: str
    modules: list[str]
    key: str


class KeyRevoked(TypedDict):
    id: str
    revoked: bool


class Usage(TypedDict):
    period: str
    plan: str
    requests: int
    by_product: dict[str, int]
    quota: int | None
    remaining: int | None


class Line(TypedDict):
    item: str
    plan: NotRequired[str]
    quantity: NotRequired[int]
    amount_micros: int | None


class ProductLine(TypedDict):
    product: str
    quantity: int
    unit_requests: int | None
    price_micros: int | None
    amount_micros: int | None


class Preview(Usage):
    product_lines: list[ProductLine]
    currency: Literal["EUR"]
    lines: list[Line]
    total_micros: int | None
    status: Literal["preview", "prices_not_configured"]
    payment_provider: Any


class PlanChanged(TypedDict):
    organization: str
    plan: str
    previous: str


def dev_mode():
    return os.getenv("AIS_DEV_MODE") == "1"


def normalize(email):
    email = email.strip().lower()
    if not EMAIL.fullmatch(email):
        raise HTTPException(422, "invalid_email")
    return email


def hash_password(password):
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **SCRYPT)
    b64 = base64.b64encode
    return (
        f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${b64(salt).decode()}${b64(key).decode()}"
    )


def check_password(password, stored):
    _, n, r, p, salt, key = stored.split("$")
    candidate = hashlib.scrypt(
        password.encode(), salt=base64.b64decode(salt), dklen=32, n=int(n), r=int(r), p=int(p)
    )
    return hmac.compare_digest(candidate, base64.b64decode(key))


# Equalizes the work done for unknown emails and wrong passwords.
_DUMMY = hash_password(secrets.token_urlsafe(16))


def one_time_token(conn, purpose, hours, **fields):
    token = "ais_tok_" + secrets.token_urlsafe(32)
    conn.execute(
        text(
            """INSERT INTO account_tokens(digest, purpose, user_id, org, email, role, created_by,
               expires_at) VALUES (:d, :purpose, :user_id, :org, :email, :role, :created_by,
               clock_timestamp() + make_interval(hours => :h))"""
        ),
        {
            "d": digest(token),
            "purpose": purpose,
            "h": hours,
            "user_id": None,
            "org": None,
            "email": None,
            "role": None,
            "created_by": None,
            **fields,
        },
    )
    return token


def new_session(conn, user_id):
    token = "ais_sess_" + secrets.token_urlsafe(32)
    hours = int(os.getenv("AIS_SESSION_TTL_HOURS", "168"))
    expires = conn.execute(
        text(
            """INSERT INTO sessions(digest, user_id, expires_at)
               VALUES (:d, :u, clock_timestamp() + make_interval(hours => :h)) RETURNING expires_at"""
        ),
        {"d": digest(token), "u": user_id, "h": hours},
    ).scalar_one()
    return {"session_token": token, "expires_at": expires.isoformat()}


@dataclass
class Account:
    conn: Connection
    user_id: str
    email: str
    verified: bool
    session: str

    def sql(self, statement, **args):
        return self.conn.execute(text(statement), args)

    def role_in(self, org, minimum="viewer"):
        """404 for non-members (no organization enumeration), 403 for insufficient role."""
        role = self.sql(
            "SELECT role FROM memberships WHERE org=:org AND user_id=:u", org=org, u=self.user_id
        ).scalar_one_or_none()
        if role is None:
            raise HTTPException(404, "not_found")
        if RANK[role] < RANK[minimum]:
            raise HTTPException(403, "org_role_forbidden")
        return role

    def mutation_role(self, org, minimum):
        # Serialize membership and key changes on one parent, then recheck authority.
        self.role_in(org, minimum)
        self.sql("SELECT id FROM organizations WHERE id=:o FOR UPDATE", o=org)
        return self.role_in(org, minimum)

    def tenant(self, org):
        """Context bound to one organization, for tables under row-level security."""
        self.sql("SELECT set_config('suite.org', :org, true)", org=org)
        return Context(self.conn, org, self.user_id, "account", [])


def session_auth(creds: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)] = None):
    token = creds.credentials if creds else ""
    if not token.startswith("ais_sess_"):
        raise HTTPException(401, "invalid_session")
    with engine.begin() as conn:
        row = (
            conn.execute(
                text(
                    """SELECT u.id, u.email, u.email_verified_at FROM sessions s JOIN users u
                       ON u.id = s.user_id WHERE s.digest=:d AND NOT s.revoked
                       AND s.expires_at > clock_timestamp()"""
                ),
                {"d": digest(token)},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(401, "invalid_session")
        yield Account(
            conn, row["id"], row["email"], row["email_verified_at"] is not None, digest(token)
        )


Session = Annotated[Account, Depends(session_auth, scope="function")]


@router.get("/plans")
def list_plans() -> dict[str, PlanSpec]:
    """Public catalogue. Prices stay null until configured by the operator."""
    return billing.plans()


@router.post("/account/signup")
def signup(spec: Signup, tasks: BackgroundTasks) -> SignupOut:
    email = normalize(spec.email)
    user_id, org = "usr_" + uuid4().hex, "org_" + secrets.token_hex(8)
    with engine.begin() as conn:
        exists = conn.execute(text("SELECT 1 FROM users WHERE email=:e"), {"e": email}).first()
        if exists:
            raise HTTPException(409, "email_taken")
        inserted = conn.execute(
            text(
                "INSERT INTO users(id, email, password_hash) VALUES (:id, :e, :h) ON CONFLICT(email) DO NOTHING"
            ),
            {"id": user_id, "e": email, "h": hash_password(spec.password)},
        )
        if not inserted.rowcount:
            raise HTTPException(409, "email_taken")
        conn.execute(
            text("INSERT INTO organizations(id, name, created_by) VALUES (:id, :n, :u)"),
            {"id": org, "n": spec.organization, "u": user_id},
        )
        conn.execute(
            text("INSERT INTO memberships(org, user_id, role) VALUES (:o, :u, 'owner')"),
            {"o": org, "u": user_id},
        )
        token = one_time_token(conn, "verify_email", 48, user_id=user_id, email=email)
        session = new_session(conn, user_id)
    return {
        "user": {"id": user_id, "email": email, "email_verified": False},
        "organization": {"id": org, "name": spec.organization, "role": "owner", "plan": "free"},
        **session,
        "email_verification": mail.delivery(tasks, email, token, "verify_email"),
    }


@router.post("/account/login")
def login(spec: Login) -> SessionOut:
    email = spec.email.strip().lower()
    with engine.begin() as conn:
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:label,0))"),
            {"label": "login:" + email},
        )
        failures = conn.execute(
            text(
                """SELECT count(*) FROM login_failures WHERE email=:e
                   AND at > clock_timestamp() - make_interval(mins => :m)"""
            ),
            {"e": email, "m": LOCKOUT_MINUTES},
        ).scalar_one()
        if failures >= LOCKOUT_ATTEMPTS:
            raise HTTPException(429, "too_many_attempts")
        row = conn.execute(
            text("SELECT id, password_hash FROM users WHERE email=:e"), {"e": email}
        ).one_or_none()
        if row is None or not check_password(spec.password, row[1] if row else _DUMMY):
            if row is None:
                check_password(spec.password, _DUMMY)
            conn.execute(text("INSERT INTO login_failures(email) VALUES (:e)"), {"e": email})
            failed = True
        else:
            conn.execute(text("DELETE FROM login_failures WHERE email=:e"), {"e": email})
            failed = False
            if row[1].split("$")[1:4] != [str(SCRYPT[k]) for k in ("n", "r", "p")]:
                conn.execute(
                    text("UPDATE users SET password_hash=:h WHERE id=:u"),
                    {"h": hash_password(spec.password), "u": row[0]},
                )
            session = new_session(conn, row[0])
    if failed:  # committed above: the failure is recorded even though the request fails
        raise HTTPException(401, "invalid_credentials")
    return session


@router.post("/account/logout")
def logout(ctx: Session) -> Done:
    ctx.sql("UPDATE sessions SET revoked=true WHERE digest=:d", d=ctx.session)
    return {"ok": True}


@router.get("/account/me")
def me(ctx: Session) -> Me:
    orgs = ctx.sql(
        """SELECT o.id, o.name, o.plan, m.role FROM memberships m JOIN organizations o
           ON o.id = m.org WHERE m.user_id=:u ORDER BY m.created_at""",
        u=ctx.user_id,
    ).mappings()
    return {
        "user": {"id": ctx.user_id, "email": ctx.email, "email_verified": ctx.verified},
        "organizations": [dict(o) for o in orgs],
    }


def consume(conn, token, purpose):
    row = (
        conn.execute(
            text(
                """UPDATE account_tokens SET used_at = clock_timestamp()
                   WHERE digest=:d AND purpose=:p AND used_at IS NULL
                   AND expires_at > clock_timestamp() RETURNING *"""
            ),
            {"d": digest(token), "p": purpose},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(400, "invalid_or_expired_token")
    return row


@router.post("/account/verify-email")
def verify_email(spec: TokenBody) -> Done:
    with engine.begin() as conn:
        row = consume(conn, spec.token, "verify_email")
        conn.execute(
            text(
                """UPDATE users SET email_verified_at = coalesce(email_verified_at, clock_timestamp())
                   WHERE id=:u AND email=:e"""
            ),
            {"u": row["user_id"], "e": row["email"]},
        )
    return {"ok": True}


@router.post("/account/password")
def change_password(spec: PasswordChange, ctx: Session) -> Done:
    stored = ctx.sql(
        "SELECT password_hash FROM users WHERE id=:u FOR UPDATE", u=ctx.user_id
    ).scalar_one()
    if not check_password(spec.current_password, stored):
        raise HTTPException(403, "invalid_credentials")
    ctx.sql(
        "UPDATE users SET password_hash=:h WHERE id=:u",
        h=hash_password(spec.new_password),
        u=ctx.user_id,
    )
    # Every other session ends; the current one stays valid.
    ctx.sql(
        "UPDATE sessions SET revoked=true WHERE user_id=:u AND digest<>:d",
        u=ctx.user_id,
        d=ctx.session,
    )
    return {"ok": True}


@router.post("/account/invitations/accept")
def accept_invitation(spec: TokenBody, ctx: Session) -> Joined:
    row = consume(ctx.conn, spec.token, "invitation")
    if not ctx.verified or row["email"] != ctx.email:
        raise HTTPException(403, "invitation_for_another_verified_email")
    inviter = ctx.sql(
        "SELECT role FROM memberships WHERE org=:o AND user_id=:u FOR SHARE",
        o=row["org"],
        u=row["created_by"],
    ).scalar_one_or_none()
    if inviter not in ("admin", "owner") or (row["role"] == "owner" and inviter != "owner"):
        raise HTTPException(403, "invitation_no_longer_authorized")
    ctx.sql(
        """INSERT INTO memberships(org, user_id, role) VALUES (:o, :u, :r)
           ON CONFLICT (org, user_id) DO NOTHING""",
        o=row["org"],
        u=ctx.user_id,
        r=row["role"],
    )
    return {"organization": row["org"], "role": ctx.role_in(row["org"])}


@router.post("/orgs")
def create_org(spec: NewOrg, ctx: Session) -> OrgOut:
    org = "org_" + secrets.token_hex(8)
    ctx.sql(
        "INSERT INTO organizations(id, name, created_by) VALUES (:o, :n, :u)",
        o=org,
        n=spec.name,
        u=ctx.user_id,
    )
    ctx.sql(
        "INSERT INTO memberships(org, user_id, role) VALUES (:o, :u, 'owner')", o=org, u=ctx.user_id
    )
    return {"id": org, "name": spec.name, "role": "owner", "plan": "free"}


@router.get("/orgs/{org}")
def get_org(org: str, ctx: Session) -> OrgDetail:
    role = ctx.role_in(org)
    row = (
        ctx.sql("SELECT id, name, plan, created_at FROM organizations WHERE id=:o", o=org)
        .mappings()
        .one()
    )
    return {**dict(row), "role": role, "limits": billing.plan(row["plan"])}


@router.get("/orgs/{org}/trust")
def public_keys(org: str, ctx: Session) -> attestations.Registry:
    from backend.modules.certification import public_registry

    ctx.role_in(org)
    return public_registry(ctx.conn, org)


@router.get("/orgs/{org}/members")
def members(org: str, ctx: Session) -> list[Member]:
    ctx.role_in(org)
    rows = ctx.sql(
        """SELECT u.id AS user_id, u.email, m.role, m.created_at FROM memberships m
           JOIN users u ON u.id = m.user_id WHERE m.org=:o ORDER BY m.created_at""",
        o=org,
    ).mappings()
    return [dict(r) for r in rows]


def disable_personal_keys(ctx, org, user_id):
    ctx.sql(
        """UPDATE api_keys SET revoked=true,revoked_at=clock_timestamp()
               WHERE org=:o AND created_by=:u AND NOT revoked""",
        o=org,
        u=user_id,
    )


def owners(ctx, org):
    return ctx.sql(
        "SELECT count(*) FROM memberships WHERE org=:o AND role='owner'", o=org
    ).scalar_one()


@router.patch("/orgs/{org}/members/{user_id}")
def change_role(org: str, user_id: str, spec: RoleChange, ctx: Session) -> RoleOut:
    mine = ctx.mutation_role(org, "admin")
    current = ctx.sql(
        "SELECT role FROM memberships WHERE org=:o AND user_id=:u FOR UPDATE", o=org, u=user_id
    ).scalar_one_or_none()
    if current is None:
        raise HTTPException(404, "not_found")
    if "owner" in (current, spec.role) and mine != "owner":
        raise HTTPException(403, "owner_required")
    if current == "owner" and spec.role != "owner" and owners(ctx, org) == 1:
        raise HTTPException(409, "last_owner")
    ctx.sql(
        "UPDATE memberships SET role=:r WHERE org=:o AND user_id=:u", r=spec.role, o=org, u=user_id
    )
    if spec.role == "viewer" and current != "viewer":
        disable_personal_keys(ctx, org, user_id)
    return {"user_id": user_id, "role": spec.role}


@router.delete("/orgs/{org}/members/{user_id}")
def remove_member(org: str, user_id: str, ctx: Session) -> Removed:
    mine = ctx.mutation_role(org, "viewer" if user_id == ctx.user_id else "admin")
    current = ctx.sql(
        "SELECT role FROM memberships WHERE org=:o AND user_id=:u FOR UPDATE", o=org, u=user_id
    ).scalar_one_or_none()
    if current is None:
        raise HTTPException(404, "not_found")
    if current == "owner" and (mine != "owner" or owners(ctx, org) == 1):
        raise HTTPException(409, "last_owner" if mine == "owner" else "owner_required")
    ctx.sql("DELETE FROM memberships WHERE org=:o AND user_id=:u", o=org, u=user_id)
    disable_personal_keys(ctx, org, user_id)
    return {"removed": user_id}


@router.post("/orgs/{org}/invitations")
def invite(org: str, spec: Invite, ctx: Session, tasks: BackgroundTasks) -> InviteOut:
    mine = ctx.mutation_role(org, "admin")
    if spec.role == "owner" and mine != "owner":
        raise HTTPException(403, "owner_required")
    if not ctx.verified:
        raise HTTPException(403, "email_not_verified")
    email = normalize(spec.email)
    token = one_time_token(
        ctx.conn, "invitation", 72, org=org, email=email, role=spec.role, created_by=ctx.user_id
    )
    return {
        "organization": org,
        "email": email,
        "role": spec.role,
        "invitation": mail.delivery(tasks, email, token, "invitation"),
    }


@router.get("/orgs/{org}/api-keys")
def list_keys(org: str, ctx: Session) -> list[KeyInfo]:
    ctx.role_in(org)
    rows = ctx.sql(
        """SELECT id, name, role, modules, created_at, created_by, revoked, revoked_at
           FROM api_keys WHERE org=:o ORDER BY created_at DESC""",
        o=org,
    ).mappings()
    return [dict(r) for r in rows]


@router.post("/orgs/{org}/api-keys")
def create_key(org: str, spec: NewKey, ctx: Session) -> NewKeyOut:
    ctx.mutation_role(org, "developer")
    if not ctx.verified:
        raise HTTPException(403, "email_not_verified")
    plan_name = ctx.sql("SELECT plan FROM organizations WHERE id=:o FOR UPDATE", o=org).scalar_one()
    limits = billing.plan(plan_name)
    modules = sorted(set(spec.modules))
    if spec.role not in roles or not set(modules) <= set(limits["modules"]):
        raise HTTPException(422, "module_not_in_plan")
    active = ctx.sql(
        "SELECT count(*) FROM api_keys WHERE org=:o AND NOT revoked", o=org
    ).scalar_one()
    if active >= limits["max_api_keys"]:
        raise HTTPException(409, "api_key_limit")
    key, kid = "ais_" + secrets.token_urlsafe(32), uuid4().hex
    ctx.sql(
        """INSERT INTO api_keys(digest, id, org, role, modules, name, created_by)
           VALUES (:d, :id, :o, :r, :m, :n, :u)""",
        d=digest(key),
        id=kid,
        o=org,
        r=spec.role,
        m=modules,
        n=spec.name,
        u=ctx.user_id,
    )
    # The secret is shown once. Only its digest is stored.
    return {"id": kid, "name": spec.name, "role": spec.role, "modules": modules, "key": key}


@router.delete("/orgs/{org}/api-keys/{key_id}")
def revoke_key(org: str, key_id: str, ctx: Session) -> KeyRevoked:
    role = ctx.mutation_role(org, "developer")
    row = ctx.sql(
        "SELECT created_by FROM api_keys WHERE org=:o AND id=:k FOR UPDATE", o=org, k=key_id
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "not_found")
    if RANK[role] < RANK["admin"] and row[0] != ctx.user_id:
        raise HTTPException(403, "org_role_forbidden")
    ctx.sql(
        """UPDATE api_keys SET revoked=true, revoked_at=coalesce(revoked_at, clock_timestamp())
           WHERE org=:o AND id=:k""",
        o=org,
        k=key_id,
    )
    return {"id": key_id, "revoked": True}


Month = Annotated[str | None, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]


class TestCheckout(Strict):
    request_id: Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]
    kind: Literal["credits", "subscription"]
    selection: Annotated[str, Field(min_length=1, max_length=40)]


class TestSettlement(Strict):
    outcome: Literal["paid", "declined"]


class CreditBalanceOut(TypedDict):
    balance: int
    granted: int
    consumed: int
    enabled: bool
    costs: dict[str, int] | None
    unit: Literal["platform_request_credit"]


class CreditEntryOut(TypedDict):
    id: str
    delta: int
    product: str
    reference: str
    created_at: datetime


class TestPriceOut(TypedDict):
    credits: int
    amount_micros: int


class PaymentTestCatalogOut(TypedDict):
    mode: Literal["local_test"]
    currency: Literal["EUR"]
    credits: dict[str, TestPriceOut]
    subscriptions: dict[str, TestPriceOut]


class CheckoutOut(TypedDict):
    org: str
    id: str
    request_id: str
    kind: Literal["credits", "subscription"]
    selection: str
    credits: int
    amount_micros: int
    state: Literal["pending", "paid", "declined"]
    created_at: datetime


@router.get("/orgs/{org}/credits")
def credit_balance(org: str, ctx: Session) -> CreditBalanceOut:
    from backend import credits

    ctx.role_in(org)
    tenant = ctx.tenant(org)
    plan_name = ctx.sql("SELECT plan FROM organizations WHERE id=:org", org=org).scalar_one()
    rates = billing.plan(plan_name).get("credit_costs")
    return {
        **credits.wallet(tenant),
        "enabled": rates is not None,
        "costs": rates,
        "unit": "platform_request_credit",
    }


@router.get("/orgs/{org}/credits/history")
def credit_history(
    org: str,
    ctx: Session,
    offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[CreditEntryOut]:
    from backend import credits

    ctx.role_in(org, "admin")
    return credits.history(ctx.tenant(org), offset, limit)


@router.get("/orgs/{org}/billing/test-catalog")
def payment_test_catalog(org: str, ctx: Session) -> PaymentTestCatalogOut:
    from backend import credits

    ctx.role_in(org, "owner")
    return {"mode": "local_test", "currency": "EUR", **credits.test_catalog()}


@router.post("/orgs/{org}/billing/checkouts")
def create_test_checkout(org: str, spec: TestCheckout, ctx: Session) -> CheckoutOut:
    from backend import credits

    ctx.mutation_role(org, "owner")
    if not ctx.verified:
        raise HTTPException(403, "email_not_verified")
    return credits.create_checkout(ctx.tenant(org), spec.request_id, spec.kind, spec.selection)


@router.get("/orgs/{org}/billing/checkouts")
def list_test_checkouts(
    org: str,
    ctx: Session,
    offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[CheckoutOut]:
    ctx.role_in(org, "admin")
    return [
        dict(row)
        for row in ctx.tenant(org)
        .sql(
            """SELECT * FROM billing_checkouts WHERE org=:org
           ORDER BY created_at DESC,id LIMIT :limit OFFSET :offset""",
            limit=limit,
            offset=offset,
        )
        .mappings()
    ]


@router.post("/orgs/{org}/billing/checkouts/{checkout}/simulate")
def simulate_payment(org: str, checkout: str, spec: TestSettlement, ctx: Session) -> CheckoutOut:
    from backend import credits

    ctx.mutation_role(org, "owner")
    if not ctx.verified:
        raise HTTPException(403, "email_not_verified")
    return credits.settle_test(ctx.tenant(org), checkout, spec.outcome)


@router.get("/orgs/{org}/usage")
def org_usage(org: str, ctx: Session, period: Month = None) -> Usage:
    ctx.role_in(org)
    return billing.usage(ctx.tenant(org), period)


@router.get("/orgs/{org}/billing/preview")
def billing_preview(org: str, ctx: Session, period: Month = None) -> Preview:
    ctx.role_in(org, "admin")
    return billing.preview(ctx.tenant(org), period)


@router.post("/orgs/{org}/subscription")
def change_plan(org: str, spec: PlanChange, ctx: Session) -> PlanChanged:
    ctx.mutation_role(org, "owner")
    catalog = billing.plans()
    if spec.plan not in catalog:
        raise HTTPException(422, "unknown_plan")
    if not catalog[spec.plan]["self_service"]:
        # No payment provider is connected: paid plans are activated by an operator.
        raise HTTPException(402, "payment_setup_required")
    previous = ctx.sql("SELECT plan FROM organizations WHERE id=:o FOR UPDATE", o=org).scalar_one()
    ctx.sql("UPDATE organizations SET plan=:p WHERE id=:o", p=spec.plan, o=org)
    tenant = ctx.tenant(org)
    tenant.sql(
        "INSERT INTO plan_changes(org, plan_from, plan_to, actor) VALUES (:org, :a, :b, :source)",
        a=previous,
        b=spec.plan,
    )
    return {"organization": org, "plan": spec.plan, "previous": previous}


def set_plan(org, plan_name, actor="operator"):
    """Operator action (CLI), e.g. after a contract is signed outside the platform."""
    if plan_name not in billing.plans():
        raise ValueError("unknown_plan")
    with engine.begin() as conn:
        previous = conn.execute(
            text("SELECT plan FROM organizations WHERE id=:o FOR UPDATE"), {"o": org}
        ).scalar_one()
        conn.execute(
            text("UPDATE organizations SET plan=:p WHERE id=:o"), {"p": plan_name, "o": org}
        )
        conn.execute(text("SELECT set_config('suite.org', :o, true)"), {"o": org})
        conn.execute(
            text(
                "INSERT INTO plan_changes(org, plan_from, plan_to, actor) VALUES (:o, :a, :b, :c)"
            ),
            {"o": org, "a": previous, "b": plan_name, "c": actor},
        )
    return {"organization": org, "plan": plan_name, "previous": previous}


def verify_email_by_operator(email):
    with engine.begin() as conn:
        done = conn.execute(
            text(
                """UPDATE users SET email_verified_at = coalesce(email_verified_at, clock_timestamp())
                   WHERE email=:e"""
            ),
            {"e": email.strip().lower()},
        ).rowcount
    return {"email": email, "verified": bool(done)}


def invitation_code_by_operator(email, org):
    """Without a mail provider: a fresh code for the pending invitation, shown once. The former one dies."""
    token = "ais_tok_" + secrets.token_urlsafe(32)
    with engine.begin() as conn:
        row = conn.execute(
            text(
                """UPDATE account_tokens SET digest=:d WHERE digest=(
                     SELECT digest FROM account_tokens WHERE purpose='invitation' AND email=:e AND org=:o
                       AND used_at IS NULL AND expires_at>clock_timestamp()
                     ORDER BY expires_at DESC LIMIT 1)
                   RETURNING role, expires_at"""
            ),
            {"d": digest(token), "e": normalize(email), "o": org},
        ).first()
    if row is None:
        raise ValueError("no_pending_invitation")
    return {
        "email": normalize(email),
        "organization": org,
        "role": row.role,
        "code": token,
        "expires_at": row.expires_at.isoformat(),
    }


def reset_password_by_operator(email):
    """Lost or stolen account: a temporary password, shown once, and every session closed."""
    password = secrets.token_urlsafe(18)
    with engine.begin() as conn:
        user = conn.execute(
            text("UPDATE users SET password_hash=:h WHERE email=:e RETURNING id"),
            {"h": hash_password(password), "e": normalize(email)},
        ).scalar_one_or_none()
        if user is None:
            raise ValueError("unknown_account")
        closed = conn.execute(
            text("UPDATE sessions SET revoked=true WHERE user_id=:u AND NOT revoked"), {"u": user}
        ).rowcount
        conn.execute(text("DELETE FROM login_failures WHERE email=:e"), {"e": normalize(email)})
    return {"email": normalize(email), "temporary_password": password, "sessions_closed": closed}


def _cleanup(now=None):  # pragma: no cover - maintenance helper for operators
    cutoff = (now or datetime.now(UTC)) - timedelta(days=1)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM login_failures WHERE at < :c"), {"c": cutoff})
