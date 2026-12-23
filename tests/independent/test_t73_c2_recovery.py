"""T73-C2. Independent durable external fences, no admission from a saved plan or signature."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier

import httpx
import pytest

from integrations.verify.cooperative import Connector, Provider
from integrations.verify.recovery import RecoveryAuthority, RecoveryRefused
from tests.independent.test_t72_c2_verify import evidence, isolated  # noqa: F401


def setup_authority(tmp_path, f):
    authority = RecoveryAuthority.provision(
        tmp_path / "authority.sqlite",
        f.org,
        1,
        f.intent.policy,
        f.intent.provider,
        f.intent.provider_key,
        actors=[f.actor],
        approvers=[f.manager],
    )
    authority.open()
    attempt = f.rt.dispatch_once(f.tx, "one", f.intent, 1, deepcopy)
    return authority, attempt


def test_lost_admission_reply_and_changed_intent_cannot_reauthorize(tmp_path, isolated):  # noqa: F811
    a, attempt = setup_authority(tmp_path, isolated)
    ticket = a(attempt)
    restored = RecoveryAuthority(a.path, a.org, 1)
    with pytest.raises(RecoveryRefused, match="already admitted"):
        restored(attempt)
    for field in ("actor", "binding", "expires_ms", "epoch", "operation", "intent"):
        changed = deepcopy(attempt)
        changed[field] = (
            changed["intent"] | {"target": "another"}
            if field == "intent"
            else changed[field] + 1
            if type(changed[field]) is int
            else "different"
        )
        with pytest.raises(RecoveryRefused):
            restored.consume(ticket, changed)
    restored.consume(ticket, attempt)
    with pytest.raises(RecoveryRefused):
        restored.consume(ticket, attempt)


@pytest.mark.parametrize("cut", ["admitted", "consumed", "finished"])
def test_stale_incarnation_and_tombstone_survive_recovery_reopen(tmp_path, isolated, cut):  # noqa: F811
    f = isolated
    a, attempt = setup_authority(tmp_path, f)
    ticket = a(attempt)
    if cut != "admitted":
        a.consume(ticket, attempt)
    signature = evidence(f.signer, attempt, "confirmed").hex()
    if cut == "finished":
        a.finish(ticket, "confirmed", signature)
    epoch = a.freeze()
    with pytest.raises(RecoveryRefused):
        a.consume(ticket, attempt)
    with pytest.raises(RecoveryRefused):
        a(attempt)
    current = RecoveryAuthority(a.path, a.org, epoch)
    if cut != "finished":
        with pytest.raises(RecoveryRefused, match="unresolved"):
            current.open()
        current.finish(ticket, "confirmed", signature)
    current.open()
    with pytest.raises(RecoveryRefused, match="already admitted"):
        current(attempt)
    assert current.ticket_for(attempt["operation"]) == ticket


def test_destination_race_has_one_consumer_and_stale_terminal_proof_is_rejected(tmp_path, isolated):  # noqa: F811
    f = isolated
    a, attempt = setup_authority(tmp_path, f)
    ticket = a(attempt)
    gate = Barrier(8, timeout=10)

    def consume(_):
        gate.wait()
        try:
            RecoveryAuthority(a.path, a.org, 1).consume(ticket, attempt)
            return True
        except RecoveryRefused:
            return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(consume, range(8))) == 1
    changed = attempt | {"actor": "wrong"}
    with pytest.raises(RecoveryRefused, match="invalid terminal"):
        a.finish(ticket, "confirmed", evidence(f.signer, changed, "confirmed").hex())
    with pytest.raises(RecoveryRefused, match="unresolved"):
        a.open()


@pytest.mark.parametrize("guard", ["none", "closed", "invalid", "unavailable"])
def test_connector_refuses_io_without_durable_valid_authority(
    tmp_path,
    isolated,  # noqa: F811
    monkeypatch,
    guard,
):
    f = isolated
    p = Provider(
        f.intent.provider,
        f.intent.provider_key,
        f.intent.policy,
        f.intent.version,
        f.intent.action,
        f.intent.target,
        "http://127.0.0.1:1/apply",
    )
    authority = RecoveryAuthority.provision(
        tmp_path / "head.sqlite",
        f.org,
        1,
        p.policy,
        p.identity,
        p.public_key,
        actors=[f.actor],
        approvers=[f.manager],
    )
    if guard == "none":
        callback = None
    elif guard == "invalid":
        callback = lambda _: "bad\nheader"
    else:
        callback = authority
        if guard == "unavailable":
            authority.path.rename(authority.path.with_suffix(".offline"))
    client = Connector([p], credential="fixture", recovery_guard=callback)
    calls = []
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **kw: calls.append(kw))
    with pytest.raises((RecoveryRefused, PermissionError, ValueError)):
        client.dispatch(f.tx, "one", f.intent, 1)
    assert calls == []
    with f.tx() as ctx:
        assert ctx.get("verify_operation", f.operation)["body"]["state"] == (
            "ready" if guard == "none" else "unknown"
        )


def test_postgres_rows_restored_before_dispatch_do_not_remove_external_tombstone(
    tmp_path,
    isolated,  # noqa: F811
    monkeypatch,
):
    f = isolated
    with f.tx() as ctx:
        prior = deepcopy(ctx.get("verify_operation", f.operation)["body"])
    p = Provider(
        f.intent.provider,
        f.intent.provider_key,
        f.intent.policy,
        f.intent.version,
        f.intent.action,
        f.intent.target,
        "http://127.0.0.1:1/apply",
    )
    a = RecoveryAuthority.provision(
        tmp_path / "outside.sqlite",
        f.org,
        1,
        p.policy,
        p.identity,
        p.public_key,
        actors=[f.actor],
        approvers=[f.manager],
    )
    a.open()
    connector = Connector([p], credential="fixture", recovery_guard=a)
    effects = []

    def apply_then_lose(client, url, **kw):
        body = kw["json"]
        a.consume(kw["headers"]["X-AIS-Recovery-Ticket"], body)
        effects.append(body)
        raise httpx.ReadTimeout("fixture lost final acknowledgement")

    monkeypatch.setattr(httpx.Client, "post", apply_then_lose)
    with pytest.raises(httpx.ReadTimeout):
        connector.dispatch(f.tx, "one", f.intent, 1)
    assert len(effects) == 1
    with f.tx() as ctx:
        assert ctx.get("verify_operation", f.operation)["body"]["state"] == "unknown"
        row = ctx.get("verify_operation", f.operation, lock=True)
        ctx.save(row, prior)
        ctx.sql(
            "DELETE FROM resources WHERE org=:org AND kind='verify_attempt' AND id=:id",
            id=f.operation,
        )
    # This is deliberate restoration of the relevant synthetic rows, not a WAL/PITR test.
    restarted = RecoveryAuthority(a.path, a.org, 1)
    connector = Connector([p], credential="fixture", recovery_guard=restarted)
    with pytest.raises(RecoveryRefused, match="already admitted"):
        connector.dispatch(f.tx, "one", f.intent, 1)
    assert len(effects) == 1
    with f.tx() as ctx:
        assert ctx.get("verify_operation", f.operation)["body"]["state"] == "unknown"
    first = effects[0]
    signature = evidence(f.signer, first, "confirmed")
    restarted.finish(restarted.ticket_for(f.operation), "confirmed", signature.hex())
    with f.tx(f.manager) as ctx:
        assert f.rt.reconcile(ctx, f.operation, "confirmed", signature)["state"] == "confirmed"


@pytest.mark.parametrize("role", ["actor", "approver"])
@pytest.mark.parametrize("moment", ["before_admission", "at_destination"])
def test_external_revocation_survives_stale_postgres_membership(
    tmp_path,
    isolated,  # noqa: F811
    role,
    moment,
):
    f = isolated
    a, attempt = setup_authority(tmp_path, f)
    ticket = a(attempt) if moment == "at_destination" else None
    identity = attempt[role]
    a.set_principal(identity, role, False)
    with f.tx(f.manager) as ctx:
        # A stale PG membership still says active. Only the independent current authority
        # knows the operator withdrawal and must refuse it at the next usage boundary.
        assert (
            ctx.sql(
                "SELECT NOT revoked FROM api_keys WHERE org=:org AND id=:identity",
                identity=identity,
            ).scalar_one()
            is True
        )
    with pytest.raises(RecoveryRefused, match="principal"):
        a(attempt) if ticket is None else a.consume(ticket, attempt)
    if ticket is not None:
        a.finish(ticket, "rejected", evidence(f.signer, attempt, "rejected").hex())


def test_empty_independent_membership_is_not_permission(tmp_path, isolated):  # noqa: F811
    f = isolated
    _, attempt = setup_authority(tmp_path, f)
    empty = RecoveryAuthority.provision(
        tmp_path / "empty.sqlite",
        f.org,
        1,
        f.intent.policy,
        f.intent.provider,
        f.intent.provider_key,
    )
    empty.open()
    with pytest.raises(RecoveryRefused, match="principal"):
        empty(attempt)
