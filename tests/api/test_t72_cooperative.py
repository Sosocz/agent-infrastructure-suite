"""The cooperative adapter binds operator policy before committing one send."""

from contextlib import contextmanager
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException

from integrations.verify.cooperative import Connector, Provider


def test_registry_and_committed_dispatch(db, monkeypatch, tmp_path):
    import httpx

    from backend.core import Context, issue
    from backend.modules import runtime as rt

    org = uuid4().hex
    manager = issue(org, "manager", ["verify"])[0]
    actor = issue(org, "agent", ["verify"])[0]
    signer = Ed25519PrivateKey.generate()
    entry = Provider(
        "test",
        signer.public_key().public_bytes_raw().hex(),
        "a" * 64,
        "v1",
        "book",
        "room",
        "http://127.0.0.1:12345/apply",
    )
    from integrations.verify.recovery import RecoveryAuthority

    authority = RecoveryAuthority.provision(
        tmp_path / "authority.sqlite",
        org,
        1,
        entry.policy,
        entry.identity,
        entry.public_key,
        actors=[actor],
        approvers=[manager],
    )
    authority.open()
    connector = Connector(
        [entry], credential="separate-test-provider-credential", recovery_guard=authority
    )
    intent = rt.Intent(
        action=entry.action,
        target=entry.target,
        version=entry.version,
        policy=entry.policy,
        provider=entry.identity,
        provider_key=entry.public_key,
        parameters={"days": 1},
    )

    @contextmanager
    def transaction(who=actor):
        with db.begin() as conn:
            ctx = Context(conn, org, who, "manager" if who == manager else "agent", ["verify"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            yield ctx

    with transaction(manager) as ctx:
        expires = (
            int(ctx.sql("SELECT extract(epoch FROM clock_timestamp())*1000").scalar_one()) + 60000
        )
        connector.approve(ctx, "approval", actor, intent, expires)
    with pytest.raises(ValueError):
        connector.check(intent.model_copy(update={"provider_key": "b" * 64}))
    with transaction() as ctx:
        operation = rt.consume(ctx, "approval", intent)
        epoch = rt.fence_worker(ctx, "approval", intent, 0)

    calls = []

    def send(client, url, **kwargs):
        with transaction() as ctx:
            assert ctx.get("verify_operation", operation)["body"]["state"] == "unknown"
        authority.consume(kwargs["headers"]["X-AIS-Recovery-Ticket"], kwargs["json"])
        calls.append(kwargs["json"])
        raise httpx.ReadTimeout("response lost")

    monkeypatch.setattr(httpx.Client, "post", send)
    with pytest.raises(httpx.ReadTimeout):
        connector.dispatch(transaction, "approval", intent, epoch)
    with pytest.raises(HTTPException):
        connector.dispatch(transaction, "approval", intent, epoch)
    assert len(calls) == 1
    attempt = calls[0]
    signature = signer.sign(rt.proof_bytes(attempt, "confirmed"))
    with transaction(manager) as ctx:
        assert rt.reconcile(ctx, operation, "confirmed", signature)["state"] == "confirmed"
    with transaction(manager) as ctx:
        assert rt.reconcile(ctx, operation, "confirmed", signature)["state"] == "confirmed"
        assert ctx.replay


def test_missing_recovery_authority_blocks_before_transaction():
    from types import SimpleNamespace

    entry = Provider(
        "test", "a" * 64, "b" * 64, "v1", "book", "room", "http://127.0.0.1:12345/apply"
    )
    connector = Connector([entry], credential="fixture")
    intent = SimpleNamespace(
        provider="test",
        provider_key=entry.public_key,
        policy=entry.policy,
        version=entry.version,
        action=entry.action,
        target=entry.target,
    )

    def forbidden_transaction():
        raise AssertionError("transaction started without recovery authority")

    with pytest.raises(PermissionError):
        connector.dispatch(forbidden_transaction, "approval", intent, 1)


def test_missing_optional_transport_blocks_before_transaction(monkeypatch):
    import builtins
    from types import SimpleNamespace

    entry = Provider(
        "test", "a" * 64, "b" * 64, "v1", "book", "room", "http://127.0.0.1:12345/apply"
    )

    def forbidden(*args):
        raise AssertionError("no transaction or guard may run without transport")

    connector = Connector([entry], credential="fixture", recovery_guard=forbidden)
    intent = SimpleNamespace(
        provider="test",
        provider_key=entry.public_key,
        policy=entry.policy,
        version=entry.version,
        action=entry.action,
        target=entry.target,
    )
    original = builtins.__import__

    def unavailable(name, *args, **kwargs):
        if name == "httpx":
            raise ModuleNotFoundError("httpx")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", unavailable)
    with pytest.raises(ModuleNotFoundError, match="httpx"):
        connector.dispatch(forbidden, "approval", intent, 1)
