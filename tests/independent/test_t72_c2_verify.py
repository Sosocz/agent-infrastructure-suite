"""T72-C2. Independent, bounded Verify schedules on a dedicated PostgreSQL database."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from itertools import product
from queue import Queue
from time import monotonic
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException


@pytest.fixture
def isolated(db):
    from backend.core import Context, issue
    from backend.modules import runtime as rt

    org = uuid4().hex
    manager = issue(org, "manager", ["verify"])[0]
    actor = issue(org, "agent", ["verify"])[0]
    signer = Ed25519PrivateKey.generate()
    intent = rt.Intent(
        action="book",
        target="room",
        version="v1",
        policy="a" * 64,
        provider="local",
        provider_key=signer.public_key().public_bytes_raw().hex(),
        parameters={"n": 2},
    )

    @contextmanager
    def transaction(who=actor):
        with db.begin() as conn:
            ctx = Context(conn, org, who, "manager" if who == manager else "agent", ["verify"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            ctx.sql("SET LOCAL lock_timeout='8s'")
            yield ctx

    with transaction(manager) as ctx:
        expires = (
            int(ctx.sql("SELECT extract(epoch FROM clock_timestamp()) * 1000").scalar_one()) + 60000
        )
        rt.approve(ctx, "one", actor, intent, expires)
    with transaction() as ctx:
        operation = rt.consume(ctx, "one", intent)
        assert rt.fence_worker(ctx, "one", intent, 0) == 1
    return SimpleNamespace(
        rt=rt,
        org=org,
        manager=manager,
        actor=actor,
        tx=transaction,
        signer=signer,
        intent=intent,
        operation=operation,
        expires=expires,
    )


class Interruption(Exception):
    pass


def evidence(signer, attempt, outcome):
    # Build exactly the wire bytes, without calling runtime.proof_bytes.
    wire = json.dumps(["ais.provider.v1", attempt, outcome], sort_keys=True, separators=(",", ":"))
    return signer.sign(wire.encode())


def assert_blocked(db, holder, waiting, future):
    with db.connect() as observer:
        deadline = monotonic() + 4
        while (
            holder
            not in observer.exec_driver_sql("SELECT pg_blocking_pids(%s)", (waiting,)).scalar_one()
        ):
            assert not future.done() and monotonic() < deadline


@pytest.mark.parametrize("first,rollback", list(product(("revoke", "reserve"), (False, True))))
def test_postgres_serializes_reservation_and_revocation(db, isolated, first, rollback):
    f = isolated
    pids = Queue()
    sends = []

    def work(action, first_tx):
        who = f.manager if action == "revoke" else f.actor
        with f.tx(who) as ctx:
            pid = ctx.sql("SELECT pg_backend_pid()").scalar_one()
            if not first_tx:
                pids.put(pid)
            if action == "revoke":
                f.rt.revoke_approval(ctx, "one")
            else:
                attempt = f.rt.reserve_send(ctx, "one", f.intent, 1)
            if first_tx:
                successor = "reserve" if action == "revoke" else "revoke"
                pending.append(pool.submit(work, successor, False))
                assert_blocked(db, pid, pids.get(timeout=4), pending[0])
                if rollback:
                    raise Interruption
        if action == "reserve":
            sends.append(attempt)

    pending = []
    with ThreadPoolExecutor(1) as pool:
        if rollback:
            with pytest.raises(Interruption):
                work(first, True)
        else:
            work(first, True)
        if first == "revoke" and not rollback:
            with pytest.raises(HTTPException) as exc:
                pending[0].result(timeout=6)
            assert exc.value.detail == "approval_inactive"
        else:
            pending[0].result(timeout=6)
    committed_send = (first == "reserve") != rollback
    with f.tx() as ctx:
        assert len(sends) == int(committed_send)
        assert ctx.get("verify_operation", f.operation)["body"]["state"] == (
            "unknown" if committed_send else "ready"
        )
        assert ctx.get("verify_approval", "one")["body"]["revoked"] == (
            first != "revoke" or not rollback
        )
        assert len(ctx.list("verify_attempt").all()) == len(sends)


@pytest.mark.parametrize("point", ["precommit", "postcommit", "io", "proof"])
def test_cut_points_do_not_authorize_another_send(isolated, point):
    f = isolated
    delivered = []

    @contextmanager
    def interrupted():
        with f.tx() as ctx:
            yield ctx
            if point == "precommit":
                raise Interruption
        if point == "postcommit":
            raise Interruption

    def send(attempt):
        with f.tx(f.manager) as ctx:
            # Even a successful revocation now cannot recall the authorized in-flight attempt.
            f.rt.revoke_approval(ctx, "one")
            assert ctx.get("verify_attempt", f.operation)["body"] == attempt
            assert ctx.get("verify_operation", f.operation)["body"]["state"] == "unknown"
        delivered.append(attempt)
        if point == "io":
            raise Interruption
        return evidence(f.signer, attempt, "confirmed")

    with pytest.raises(Interruption):
        answer = f.rt.dispatch_once(interrupted, "one", f.intent, 1, send)
        assert point == "proof"
        with f.tx(f.manager) as ctx:
            f.rt.reconcile(ctx, f.operation, "confirmed", answer)
            raise Interruption
    with f.tx() as ctx:
        stored = ctx.get("verify_operation", f.operation)["body"]
        assert stored["state"] == ("ready" if point == "precommit" else "unknown")
        if point == "precommit":
            assert not delivered and not ctx.list("verify_attempt").all()
            assert f.rt.fence_worker(ctx, "one", f.intent, 1) == 2
    with pytest.raises(HTTPException) as exc:
        f.rt.dispatch_once(f.tx, "one", f.intent, 1, send)
    assert exc.value.detail == "operation_unavailable"
    assert len(delivered) == int(point in ("io", "proof"))
    if point == "precommit":
        f.rt.dispatch_once(f.tx, "one", f.intent, 2, send)
        assert len(delivered) == 1 and delivered[0]["epoch"] == 2


def test_reconcile_requires_exact_commitment_and_one_final_outcome(isolated):
    f = isolated
    attempt = f.rt.dispatch_once(f.tx, "one", f.intent, 1, deepcopy)
    assert attempt["expires_ms"] == f.expires
    assert attempt["provider_idempotency_key"] == attempt["operation"] == f.operation
    wrong = Ed25519PrivateKey.generate()
    signatures = [evidence(wrong, attempt, "confirmed"), evidence(f.signer, attempt, "rejected")]
    for field, value in (
        ("actor", f.manager),
        ("epoch", 2),
        ("expires_ms", f.expires + 1),
        ("organization", uuid4().hex),
        ("binding", "b" * 64),
        ("provider_idempotency_key", "b" * 64),
        ("intent", attempt["intent"] | {"parameters": {"n": 3}}),
    ):
        signatures.append(evidence(f.signer, attempt | {field: value}, "confirmed"))
    for signature in signatures:
        with pytest.raises(HTTPException) as exc, f.tx(f.manager) as ctx:
            f.rt.reconcile(ctx, f.operation, "confirmed", signature)
        assert exc.value.detail == "invalid_provider_proof"
    with f.tx() as ctx:
        assert ctx.get("verify_operation", f.operation)["body"]["state"] == "unknown"

    def resolve(outcome):
        signature = evidence(f.signer, attempt, outcome)
        try:
            with f.tx(f.manager) as ctx:
                result = f.rt.reconcile(ctx, f.operation, outcome, signature)
                return result["state"], ctx.replay
        except HTTPException as error:
            assert error.detail == "conflicting_provider_proof"
            return None, False

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(resolve, ("confirmed", "rejected")))
    assert results.count((None, False)) == 1
    with f.tx() as ctx:
        state = ctx.get("verify_operation", f.operation)["body"]["state"]
        assert state in ("confirmed", "rejected") and (state, False) in results
    assert resolve(state) == (state, True)
