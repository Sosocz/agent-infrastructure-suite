"""Local independent fence. PostgreSQL and the external fixture fail separately."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from integrations.verify.recovery import RecoveryAuthority, RecoveryRefused


@pytest.fixture
def recovery(db, tmp_path):
    from backend.core import Context, issue
    from backend.modules import runtime as rt

    org = uuid4().hex
    manager = issue(org, "manager", ["verify"])[0]
    actor = issue(org, "agent", ["verify"])[0]
    provider = Ed25519PrivateKey.generate()
    intent = rt.Intent(
        action="book",
        target="room",
        version="v1",
        policy="a" * 64,
        provider="local",
        provider_key=provider.public_key().public_bytes_raw().hex(),
        parameters={"days": 1},
    )

    @contextmanager
    def transaction(who=actor):
        with db.begin() as conn:
            ctx = Context(conn, org, who, "manager" if who == manager else "agent", ["verify"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            yield ctx

    with transaction(manager) as c:
        expiry = (
            c.sql("SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint").scalar_one()
            + 60000
        )
        rt.approve(c, "one", actor, intent, expiry)
    with transaction() as c:
        op = rt.consume(c, "one", intent)
        epoch = rt.fence_worker(c, "one", intent, 0)
    with transaction() as c:
        attempt = rt.reserve_send(c, "one", intent, epoch)
    authority = RecoveryAuthority.provision(
        tmp_path / "independent.sqlite",
        org,
        1,
        intent.policy,
        intent.provider,
        intent.provider_key,
        actors=[actor],
        approvers=[manager],
    )
    return authority, attempt, provider, transaction, manager, op


def test_closed_default_and_unknown_retained(recovery):
    a, attempt, _, tx, _, op = recovery
    with pytest.raises(RecoveryRefused):
        a(attempt)
    with tx() as c:
        assert c.get("verify_operation", op)["body"]["state"] == "unknown"
    assert a.ticket_for(op) is None


def test_one_independent_admission_even_after_pg_rollback(recovery):
    a, attempt, _, _, _, op = recovery
    a.open()

    def claim(_):
        try:
            return a(attempt)
        except RecoveryRefused:
            return None

    with ThreadPoolExecutor(32) as pool:
        tickets = [x for x in pool.map(claim, range(32)) if x]
    assert len(tickets) == 1
    # Restoring a pre-dispatch PG image cannot remove this independent tombstone.
    reloaded = RecoveryAuthority(a.path, a.org, 1)
    with pytest.raises(RecoveryRefused, match="already admitted"):
        reloaded(attempt)
    reloaded.consume(tickets[0], attempt)
    with pytest.raises(RecoveryRefused):
        reloaded.consume(tickets[0], attempt)
    with pytest.raises(RecoveryRefused, match="unresolved"):
        reloaded.open()
    assert reloaded.ticket_for(op) == tickets[0]


def test_epoch_changed_before_destination_and_old_proof(recovery):
    from backend.modules.runtime import proof_bytes

    a, attempt, provider, _, _, _op = recovery
    a.open()
    ticket = a(attempt)
    epoch = a.freeze()
    with pytest.raises(RecoveryRefused):
        a.consume(ticket, attempt)
    current = RecoveryAuthority(a.path, a.org, epoch)
    with pytest.raises(RecoveryRefused):
        current.open()
    with pytest.raises(RecoveryRefused):
        a(attempt)
    signature = provider.sign(proof_bytes(attempt, "rejected")).hex()
    current.finish(ticket, "rejected", signature)
    current.finish(ticket, "rejected", signature)
    with pytest.raises(RecoveryRefused, match="contradictory"):
        current.finish(ticket, "confirmed", provider.sign(proof_bytes(attempt, "confirmed")).hex())
    current.open()
    with pytest.raises(RecoveryRefused, match="already admitted"):
        current(attempt)


@pytest.mark.parametrize("reason", ["org", "policy", "provider", "key", "attempt", "missing"])
def test_authority_binding_and_unavailability(recovery, reason):
    a, attempt, _, _, _, _ = recovery
    a.open()
    if reason == "missing":
        a.path.rename(a.path.with_suffix(".offline"))
    elif reason == "org":
        attempt = attempt | {"organization": "other"}
    elif reason == "attempt":
        attempt = attempt | {"provider_idempotency_key": "other"}
    else:
        field = {"policy": "policy", "provider": "provider", "key": "provider_key"}[reason]
        attempt = attempt | {"intent": attempt["intent"] | {field: "b" * 64}}
    with pytest.raises(RecoveryRefused):
        a(attempt)


def test_wrong_final_proof_does_not_clear_exposure(recovery):
    from backend.modules.runtime import proof_bytes

    a, attempt, _, _, _, _ = recovery
    a.open()
    ticket = a(attempt)
    bad = Ed25519PrivateKey.generate().sign(proof_bytes(attempt, "confirmed")).hex()
    with pytest.raises(RecoveryRefused, match="terminal"):
        a.finish(ticket, "confirmed", bad)
    with pytest.raises(RecoveryRefused, match="unresolved"):
        a.open()


@pytest.mark.parametrize("role", ["actor", "approver"])
@pytest.mark.parametrize("point", ["claim", "destination"])
def test_current_revocation_outside_restored_iam(recovery, role, point):
    from backend.modules.runtime import proof_bytes

    a, attempt, provider, _, _, _ = recovery
    a.open()
    ticket = None if point == "claim" else a(attempt)
    identity = attempt[role]
    a.set_principal(identity, role, False)
    with pytest.raises(RecoveryRefused, match="principal"):
        a(attempt) if point == "claim" else a.consume(ticket, attempt)
    if ticket:
        # Revocation never prevents settling a previously possible external effect.
        a.finish(ticket, "rejected", provider.sign(proof_bytes(attempt, "rejected")).hex())
