"""T73-C2. Current authorization at Verify execution and authenticated outcome recovery."""

from copy import deepcopy
from dataclasses import replace
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException

from integrations.verify.cooperative import Connector, Provider
from tests.independent.test_t72_c2_verify import evidence, isolated  # noqa: F401


@pytest.mark.parametrize("kind", ["actor", "manager", "grant", "expired", "approval"])
def test_removed_authority_prevents_any_send(db, isolated, kind):  # noqa: F811
    from backend.core import revoke

    f = isolated
    if kind in {"actor", "manager"}:
        assert revoke(f.actor if kind == "actor" else f.manager)
    elif kind == "approval":
        with f.tx(f.manager) as ctx:
            f.rt.revoke_approval(ctx, "one")
    else:
        with f.tx() as ctx:
            if kind == "grant":
                ctx.sql(
                    "UPDATE api_keys SET modules=ARRAY['audit']::text[] WHERE org=:org AND id=:source"
                )
            else:
                row = ctx.get("verify_approval", "one", lock=True)
                now = ctx.sql(
                    "SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint"
                ).scalar_one()
                ctx.save(row, row["body"] | {"expires_ms": now - 1})
    sends = []
    with pytest.raises(HTTPException):
        f.rt.dispatch_once(f.tx, "one", f.intent, 1, sends.append)
    assert sends == []
    with f.tx() as ctx:
        assert ctx.get("verify_operation", f.operation)["body"]["state"] == "ready"
        assert not ctx.list("verify_attempt").all()


def test_operator_registry_change_requires_matching_committed_intent(isolated):  # noqa: F811
    f = isolated
    intent = f.intent
    provider = Provider(
        intent.provider,
        intent.provider_key,
        intent.policy,
        intent.version,
        intent.action,
        intent.target,
        "http://127.0.0.1:1/apply",
    )
    for field in ("policy", "public_key", "version", "action", "target"):
        value = "b" * 64 if field in {"policy", "public_key"} else "new"
        connector = Connector([replace(provider, **{field: value})], credential="fixture")
        with pytest.raises(ValueError, match="unapproved provider binding"):
            connector.dispatch(f.tx, "one", intent, 1)
    with f.tx() as ctx:
        assert ctx.get("verify_operation", f.operation)["body"]["state"] == "ready"
        assert not ctx.list("verify_attempt").all()


def test_context_role_string_cannot_impersonate_manager_or_other_tenant(db, isolated):  # noqa: F811
    from backend.core import Context

    f = isolated
    for org, person in ((f.org, f.actor), (uuid4().hex, f.manager)):
        with pytest.raises(HTTPException) as exc, db.begin() as conn:
            ctx = Context(conn, org, person, "manager", ["verify"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            f.rt.revoke_approval(ctx, "one")
        assert exc.value.detail == "inactive_principal"
    with f.tx() as ctx:
        assert ctx.get("verify_approval", "one")["body"]["revoked"] is False


def test_reconcile_after_approval_revocation_never_grants_new_send(isolated):  # noqa: F811
    f = isolated
    attempt = f.rt.dispatch_once(f.tx, "one", f.intent, 1, deepcopy)
    with f.tx(f.manager) as ctx:
        f.rt.revoke_approval(ctx, "one")
    signature = evidence(f.signer, attempt, "confirmed")
    with f.tx(f.manager) as ctx:
        result = f.rt.reconcile(ctx, f.operation, "confirmed", signature)
        assert result["state"] == "confirmed"
    with pytest.raises(HTTPException):
        f.rt.dispatch_once(f.tx, "one", f.intent, 1, lambda _: pytest.fail("new effect"))


def test_other_signed_operation_does_not_resolve_unknown(isolated):  # noqa: F811
    f = isolated
    attempt = f.rt.dispatch_once(f.tx, "one", f.intent, 1, deepcopy)
    altered = deepcopy(attempt)
    altered["operation"] = "0" * 64
    signature = evidence(f.signer, altered, "confirmed")
    with pytest.raises(HTTPException, match="invalid_provider_proof"), f.tx(f.manager) as ctx:
        f.rt.reconcile(ctx, f.operation, "confirmed", signature)
    with f.tx() as ctx:
        assert ctx.get("verify_operation", f.operation)["body"]["state"] == "unknown"
    wrong = Ed25519PrivateKey.generate()
    with pytest.raises(HTTPException), f.tx(f.manager) as ctx:
        f.rt.reconcile(ctx, f.operation, "confirmed", evidence(wrong, attempt, "confirmed"))
