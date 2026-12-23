"""T73-C2B. Transaction binding under real PostgreSQL, synthetic provider only."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from queue import Queue
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException

from tests.independent.test_t72_c2_verify import (
    Interruption,
    assert_blocked,
    evidence,
    isolated,  # noqa: F401
)


@pytest.fixture
def coupled(db, isolated, tmp_path):  # noqa: F811
    from backend.core import Context
    from backend.modules import agent_economics as econ
    from integrations.verify.cooperative import Connector, Provider
    from integrations.verify.recovery import RecoveryAuthority

    f = isolated

    @contextmanager
    def tx(who=f.actor, grants=None):
        with db.begin() as conn:
            c = Context(
                conn,
                f.org,
                who,
                "manager" if who == f.manager else "agent",
                ["verify", "economics"] if grants is None else grants,
            )
            c.sql("SELECT set_config('suite.org',:org,true)")
            c.sql("SET LOCAL lock_timeout='8s'")
            yield c

    with tx(f.manager) as c:
        c.sql("UPDATE api_keys SET modules=ARRAY['verify','economics'] WHERE org=:org")
        binding = c.get("verify_approval", "one")["body"]["binding"]
        econ.open_reservations(c, "budget", 100, f.intent.provider_key, "local")
    quote = {
        "org": f.org,
        "pool": "budget",
        "operation": f.operation,
        "actor": f.actor,
        "provider": "local",
        "scope": binding,
        "unit": "DEMO-credit-v1",
        "bound": 10,
        "expires_ms": f.expires,
        "quote_id": "one",
    }

    def signed(body, domain="ais.economics.bound.v1", signer=f.signer):
        return signer.sign(
            json.dumps(
                [domain, body], sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
        ).hex()

    def reserve(**changes):
        q = quote | changes
        with tx(q["actor"]) as c:
            econ.reserve_credits(c, "budget", q, signed(q))
        return q

    def before(c, attempt):
        return econ.mark_bound_attempt(c, "budget", attempt)

    def state():
        with tx(f.manager) as c:
            op = c.get("verify_operation", f.operation)["body"]["state"]
            reservations = c.list("economic_reservation").all()
            credit = reservations[0]["body"]["state"] if reservations else None
            balance = econ.reservation_balance(c, "budget")
            attempts = len(c.list("verify_attempt").all())
            return op, credit, balance["held"], attempts

    authority = RecoveryAuthority.provision(
        tmp_path / "authority.sqlite",
        organization=f.org,
        epoch=1,
        policy=f.intent.policy,
        provider="local",
        provider_key=f.intent.provider_key,
        actors=[f.actor],
        approvers=[f.manager],
    )
    authority.open()
    provider = Provider(
        "local",
        f.intent.provider_key,
        f.intent.policy,
        "v1",
        "book",
        "room",
        "http://127.0.0.1:8765/effect",
        "budget",
    )
    connector = Connector([provider], credential="synthetic", recovery_guard=authority)
    return SimpleNamespace(
        f=f,
        tx=tx,
        e=econ,
        reserve=reserve,
        quote=quote,
        signed=signed,
        before=before,
        state=state,
        connector=connector,
        authority=authority,
        provider=provider,
    )


def dispatch(c, send=lambda attempt: attempt, tx=None):
    f = c.f
    return f.rt.dispatch_once(tx or c.tx, "one", f.intent, 1, send, before_send_commit=c.before)


@pytest.mark.parametrize(
    "changes",
    [
        {"scope": "f" * 64},
        {"operation": "other"},
    ],
)
def test_mismatched_valid_quote_rolls_back_verify(coupled, changes):
    c = coupled
    c.reserve(**changes)
    calls = []
    with pytest.raises(HTTPException):
        dispatch(c, calls.append)
    assert c.state() == ("ready", "reserved", 10, 0)
    assert calls == []


@pytest.mark.parametrize("failure", ["absent", "cancelled", "expired", "frozen", "wrong_key"])
def test_unavailable_reserve_prevents_dispatch(coupled, monkeypatch, failure):
    c = coupled
    if failure == "wrong_key":
        key = Ed25519PrivateKey.generate()
        with c.tx() as ctx:
            row = ctx.get("economic_pool", c.e._credit_id("budget"), lock=True)
            ctx.save(row, row["body"] | {"public_key": key.public_key().public_bytes_raw().hex()})
        # The alternate key really signs the quote; Verify still pins its own key.
        with c.tx() as ctx:
            c.e.reserve_credits(ctx, "budget", c.quote, c.signed(c.quote, signer=key))
    elif failure != "absent":
        c.reserve()
    if failure == "cancelled":
        with c.tx() as ctx:
            c.e.cancel_reservation(ctx, "budget", c.f.operation)
    elif failure == "expired":
        monkeypatch.setattr(c.e, "_credit_ms", lambda ctx: c.f.expires + 1)
    elif failure == "frozen":
        with c.tx() as ctx:
            row = ctx.get("economic_pool", c.e._credit_id("budget"), lock=True)
            ctx.save(row, row["body"] | {"frozen": True})
    calls = []
    with pytest.raises(HTTPException):
        dispatch(c, calls.append)
    assert c.state()[0] == "ready" and c.state()[3] == 0
    assert calls == []


@pytest.mark.parametrize("mode", ["context_grant", "stored_grant", "revoked"])
def test_economic_permission_checked_inside_dispatch(coupled, mode):
    c = coupled
    c.reserve()
    tx = c.tx
    if mode == "context_grant":
        tx = lambda: c.tx(grants=["verify"])
    else:
        with c.tx(c.f.manager) as ctx:
            if mode == "stored_grant":
                ctx.sql("UPDATE api_keys SET modules=ARRAY['verify'] WHERE id=:id", id=c.f.actor)
            else:
                ctx.sql("UPDATE api_keys SET revoked=true WHERE id=:id", id=c.f.actor)
    with pytest.raises(HTTPException):
        dispatch(c, tx=tx)
    assert c.state() == ("ready", "reserved", 10, 0)


def test_precommit_exception_rolls_back_both_transitions(coupled):
    c = coupled
    c.reserve()

    @contextmanager
    def interrupted():
        with c.tx() as ctx:
            yield ctx
            raise Interruption()

    with pytest.raises(Interruption):
        dispatch(c, tx=interrupted)
    assert c.state() == ("ready", "reserved", 10, 0)
    with c.tx() as ctx:
        assert len(ctx.list("economic_entry").all()) == 1


def test_quote_for_another_active_actor_does_not_bind(coupled):
    from backend.core import issue

    c = coupled
    other = issue(c.f.org, "agent", ["verify", "economics"])[0]
    c.reserve(actor=other)
    with pytest.raises(HTTPException, match="economic_wrong_actor"):
        dispatch(c)
    assert c.state() == ("ready", "reserved", 10, 0)


def test_signed_quote_from_another_provider_does_not_bind(coupled):
    c = coupled
    with c.tx() as ctx:
        row = ctx.get("economic_pool", c.e._credit_id("budget"), lock=True)
        ctx.save(row, row["body"] | {"provider": "different"})
    c.reserve(provider="different")
    with pytest.raises(HTTPException, match="economic_attempt_mismatch"):
        dispatch(c)
    assert c.state() == ("ready", "reserved", 10, 0)


@pytest.mark.parametrize("deadline", ["quote", "approval"])
def test_deadlines_rechecked_after_pool_lock(coupled, monkeypatch, deadline):
    c = coupled
    q = c.reserve(expires_ms=c.f.expires - 10000)
    original = c.e._credit_pool
    observed = []

    def clock_after_lock(ctx, pool):
        row = original(ctx, pool)
        observed.append(True)
        # Model passage of time during the blocking lock, not a forged quote.
        now = q["expires_ms"] + 1 if deadline == "quote" else c.f.expires + 1
        monkeypatch.setattr(c.e, "_credit_ms", lambda ctx: now)
        return row

    monkeypatch.setattr(c.e, "_credit_pool", clock_after_lock)
    with pytest.raises(HTTPException):
        dispatch(c)
    assert observed
    assert c.state() == ("ready", "reserved", 10, 0)


@pytest.mark.parametrize("epoch", [999, True])
def test_helper_refuses_caller_modified_attempt(coupled, epoch):
    c = coupled
    c.reserve()
    with pytest.raises(HTTPException, match="economic_attempt_mismatch"), c.tx() as ctx:
        attempt = c.f.rt.reserve_send(ctx, "one", c.f.intent, 1)
        c.before(ctx, attempt | {"epoch": epoch})
    assert c.state() == ("ready", "reserved", 10, 0)


@pytest.mark.parametrize("field,value", [("pool", "other"), ("unit", "OTHER")])
def test_helper_checks_explicit_pool_and_demo_unit(coupled, field, value):
    c = coupled
    with c.tx() as ctx:
        row = ctx.get("economic_pool", c.e._credit_id("budget"), lock=True)
        ctx.save(row, row["body"] | {field: value})
    c.reserve(**({"unit": value} if field == "unit" else {}))
    with pytest.raises(HTTPException) as exc:
        dispatch(c)
    assert exc.value.detail in {"economic_attempt_mismatch", "economic_projection_divergence"}
    assert c.state() == ("ready", "reserved", 10, 0)


@pytest.mark.parametrize("guard_denied", [False, True])
def test_connector_commits_both_before_guard_and_io(coupled, monkeypatch, guard_denied):
    c = coupled
    c.reserve()
    calls = []

    def guard(attempt):
        assert c.state() == ("unknown", "unknown", 10, 1)
        if guard_denied:
            raise PermissionError("closed")
        return c.authority(attempt)

    def post(self, url, *, json, headers):
        assert c.state() == ("unknown", "unknown", 10, 1)
        c.authority.consume(headers["X-AIS-Recovery-Ticket"], json)
        calls.append(json)
        raise httpx.ReadTimeout("effect may already exist")

    monkeypatch.setattr(httpx.Client, "post", post)
    c.connector.recovery_guard = guard
    with pytest.raises(PermissionError if guard_denied else httpx.ReadTimeout):
        c.connector.dispatch(c.tx, "one", c.f.intent, 1)
    assert c.state() == ("unknown", "unknown", 10, 1)
    assert len(calls) == (0 if guard_denied else 1)
    with c.tx() as ctx:
        assert c.e.cancel_reservation(ctx, "budget", c.f.operation)["state"] == "unknown"
    with pytest.raises(HTTPException):
        c.connector.dispatch(c.tx, "one", c.f.intent, 1)
    assert len(calls) == (0 if guard_denied else 1)


@pytest.mark.parametrize(
    "first,rollback",
    [
        ("cancel", False),
        ("dispatch", False),
        ("cancel", True),
        ("dispatch", True),
    ],
)
def test_cancel_dispatch_race_has_one_linearization_point(db, coupled, first, rollback):
    c = coupled
    c.reserve()
    pids = Queue()
    sends = []
    pending = []

    def work(action, first_tx):
        with c.tx() as ctx:
            pid = ctx.sql("SELECT pg_backend_pid()").scalar_one()
            if not first_tx:
                pids.put(pid)
            if action == "cancel":
                c.e.cancel_reservation(ctx, "budget", c.f.operation)
            else:
                attempt = c.f.rt.reserve_send(ctx, "one", c.f.intent, 1)
                c.before(ctx, attempt)
            if first_tx:
                following = "dispatch" if action == "cancel" else "cancel"
                pending.append(pool.submit(work, following, False))
                assert_blocked(db, pid, pids.get(timeout=4), pending[0])
                if rollback:
                    raise Interruption()
        if action == "dispatch":
            sends.append(attempt)

    with ThreadPoolExecutor(1) as pool:
        if rollback:
            with pytest.raises(Interruption):
                work(first, True)
        else:
            work(first, True)
        if first == "cancel" and not rollback:
            with pytest.raises(HTTPException):
                pending[0].result(timeout=6)
        else:
            pending[0].result(timeout=6)
    sent = (first == "dispatch") != rollback
    assert len(sends) == int(sent)
    assert c.state() == (("unknown", "unknown", 10, 1) if sent else ("ready", "cancelled", 0, 0))


@pytest.mark.parametrize("first", ["effect", "usage"])
def test_effect_and_cost_proofs_are_not_interchangeable(coupled, first):
    c = coupled
    c.reserve()
    attempt = dispatch(c)
    proof = {
        "org": c.f.org,
        "pool": "budget",
        "operation": c.f.operation,
        "provider": "local",
        "scope": c.quote["scope"],
        "unit": "DEMO-credit-v1",
        "amount": 4,
        "usage_id": "final",
        "outcome": "charged",
        "final": True,
    }
    effect = evidence(c.f.signer, attempt, "confirmed")
    usage = c.signed(proof, domain="ais.economics.receipt.v1")

    def confirm():
        with c.tx(c.f.manager) as ctx:
            c.f.rt.reconcile(ctx, c.f.operation, "confirmed", effect)

    def settle():
        with c.tx(c.f.manager) as ctx:
            c.e.settle_reservation(ctx, "budget", proof, usage)

    with pytest.raises(HTTPException), c.tx(c.f.manager) as ctx:
        c.f.rt.reconcile(ctx, c.f.operation, "confirmed", bytes.fromhex(usage))
    with pytest.raises(HTTPException), c.tx(c.f.manager) as ctx:
        c.e.settle_reservation(ctx, "budget", proof, effect.hex())
    if first == "effect":
        confirm()
        assert c.state()[:3] == ("confirmed", "unknown", 10)
        settle()
    else:
        settle()
        assert c.state()[:3] == ("unknown", "settled", 0)
        confirm()
    assert c.state() == ("confirmed", "settled", 0, 1)
