"""T45 bounded temporal oracle and real PostgreSQL trace replay."""

from itertools import product
from types import SimpleNamespace
from uuid import uuid4

from ais_client import Client, mcp

from tests.api.test_sdk_products import URL, transport  # noqa:F401

HASH = "1" * 64


def oracle(word):
    # Independently specify the valid event language, then infer a confirmed effect.
    # Approval observed at index i expires at i+3. This is a half-open interval.
    a = [i for i, x in enumerate(word) if x == "A"]
    d = [i for i, x in enumerate(word) if x == "D"]
    cancelled = [i for i, x in enumerate(word) if x in "CX"]
    observations = [i for i, x in enumerate(word) if x in "TPR"]
    outcomes = set(word) & set("PR")
    valid = len(a) <= 1 and len(d) <= 1 and len(outcomes) <= 1
    if a:
        valid &= all(i > a[0] for i in cancelled)
    if d:
        valid &= bool(a and a[0] < d[0] < a[0] + 3 and all(i > d[0] for i in cancelled))
    if observations:
        valid &= bool(d and d[0] < min(observations))
    if not valid:
        return True, "UNKNOWN"
    if outcomes:
        return False, "APPLIED" if "P" in outcomes else "REFUSED"
    return False, "UNKNOWN" if d else "UNOBSERVED"


def test_all_prefixes(db):
    from backend.modules.runtime import advance, initial

    events = {
        "A": "approval_observed",
        "C": "cancel_requested",
        "X": "intent_changed",
        "D": "dispatched",
        "T": "timeout",
        "P": "applied",
        "R": "refused",
    }
    for n in range(1, 6):
        for word in product(events, repeat=n):
            state = initial()
            for i, k in enumerate(word):
                f = SimpleNamespace(
                    kind=events[k], at_ms=i, seq=i + 1, binding_sha256=HASH, expires_ms=i + 3
                )
                state = advance(state, f, HASH)
            assert (bool(state["violation"]), state["effect"]) == oracle(word), word


def test_runtime_observer(transport):  # noqa:F811
    from backend.core import issue

    org = uuid4().hex
    _, m = issue(org, "manager", ["verify"])
    kid, o = issue(org, "observer", ["verify"])
    _, other = issue(org, "observer", ["verify"])
    _, foreign = issue(uuid4().hex, "manager", ["verify"])
    with (
        Client(URL, m, transport=transport) as manager,
        Client(URL, o, transport=transport) as observer,
        Client(URL, other, transport=transport) as stranger,
        Client(URL, foreign, transport=transport) as outside,
    ):
        prepared = manager.verify.prepare(
            {
                "revision": "r1",
                "observer": kid,
                "artifacts": {"a": HASH, "b": HASH},
                "request_id": "prep",
                "criterion_sha256": "a" * 64,
            }
        )
        job = prepared["id"]
        base = {"scope": prepared["scope"], "item": "a", "binding_sha256": HASH}

        def emit(n, kind, client=observer, error=False, **fields):
            fact = base | {"seq": n, "at_ms": n, "kind": kind} | fields
            output = mcp.call_tool(
                client, "ais_verify_runtime_observe", {"job_id": job, "fact": fact}
            )
            assert output["isError"] == error, output
            return output.get("structuredContent")

        def read(client):
            return mcp.call_tool(client, "ais_verify_runtime_status", {"job_id": job, "item": "a"})

        assert read(outside)["isError"]
        assert read(manager)["structuredContent"]["effect"] == "UNOBSERVED"
        for client in (manager, stranger):
            emit(1, "approval_observed", client, error=True, expires_ms=3)
        emit(1, "approval_observed", expires_ms=3)
        emit(3, "timeout", error=True)
        sent = emit(2, "dispatched")
        emit(2, "cancel_requested", error=True)
        emit(3, "cancel_requested")
        assert emit(4, "timeout")["effect"] == "UNKNOWN"
        assert emit(5, "applied")["effect"] == "APPLIED"
        assert emit(2, "dispatched") == sent
        assert read(manager)["structuredContent"]["effect"] == "APPLIED"
        emit(6, "timeout", at_ms=1, error=True)
        assert emit(6, "refused")["violation"] == "contradictory_outcomes"
        assert emit(7, "applied")["effect"] == "UNKNOWN"
        assert (
            emit(1, "dispatched", item="b", binding_sha256="b" * 64)["violation"]
            == "binding_mismatch"
        )
        assert manager.verify.status(job)["unresolved"] == ["a", "b"]


def test_preventive_boundary(db):
    from concurrent.futures import ThreadPoolExecutor

    import pytest
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from fastapi import HTTPException

    from backend.core import Context, issue
    from backend.modules import runtime as rt

    org = uuid4().hex
    manager = issue(org, "manager", ["verify"])[0]
    actor = issue(org, "agent", ["verify"])[0]
    provider = Ed25519PrivateKey.generate()
    intent = rt.Intent(
        action="book",
        target="room",
        version="1",
        policy=HASH,
        provider="calendar",
        provider_key=provider.public_key().public_bytes_raw().hex(),
        parameters={"days": 1},
    )

    def server_ms():
        with db.connect() as conn:
            return conn.exec_driver_sql(
                "SELECT floor(extract(epoch FROM clock_timestamp()) * 1000)::bigint"
            ).scalar_one()

    expires = server_ms() + 60000

    def call(who, fn, *args, rollback=False, tenant=org):
        with db.begin() as conn:
            ctx = Context(conn, tenant, who, "manager" if who == manager else "agent", ["verify"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            result = fn(ctx, *args)
            if rollback:
                raise RuntimeError("interruption")
            return result

    call(manager, rt.approve, "one", actor, intent, expires)
    with pytest.raises(RuntimeError):
        call(actor, rt.consume, "one", intent, rollback=True)
    with ThreadPoolExecutor(2) as pool:
        ids = list(pool.map(lambda _: call(actor, rt.consume, "one", intent), range(2)))
    assert ids[0] == ids[1]
    with pytest.raises(HTTPException):
        call(actor, rt.consume, "one", intent.model_copy(update={"version": "2"}))
    foreign = uuid4().hex
    outside = issue(foreign, "agent", ["verify"])[0]
    with pytest.raises(HTTPException) as error:
        call(outside, rt.consume, "one", intent, tenant=foreign)
    assert error.value.status_code == 404
    assert call(actor, rt.fence_worker, "one", intent, 0) == 1
    assert call(actor, rt.fence_worker, "one", intent, 1) == 2
    with pytest.raises(HTTPException):
        call(actor, rt.reserve_send, "one", intent, 1)
    with pytest.raises(RuntimeError):
        call(actor, rt.reserve_send, "one", intent, 2, rollback=True)

    def send(_):
        try:
            return call(actor, rt.reserve_send, "one", intent, 2)
        except HTTPException as exc:
            assert exc.status_code == 409

    with ThreadPoolExecutor(2) as pool:
        attempts = list(pool.map(send, range(2)))
    assert attempts.count(None) == 1
    attempt = next(a for a in attempts if a)
    assert attempt["state"] == "unknown"
    assert send(None) is None  # interrupted after commit, before I/O
    call(manager, rt.revoke_approval, "one")
    # Fake provider applies the in-flight action, response lost.
    signature = provider.sign(rt.proof_bytes(attempt, "confirmed"))
    assert send(None) is None
    with pytest.raises(HTTPException):
        call(manager, rt.reconcile, ids[0], "rejected", signature)
    with pytest.raises(RuntimeError):
        call(manager, rt.reconcile, ids[0], "confirmed", signature, rollback=True)
    final = call(manager, rt.reconcile, ids[0], "confirmed", signature)
    assert final["state"] == "confirmed"
    rt.verify_proof(attempt, "confirmed", bytes.fromhex(final["signature"]), provider.public_key())
    undo = intent.model_copy(update={"action": "cancel", "compensates": ids[0]})
    call(manager, rt.approve, "undo", actor, undo, expires)
    assert call(actor, rt.consume, "undo", undo) != ids[0]
    call(manager, rt.revoke_approval, "undo")
    with pytest.raises(HTTPException):
        call(actor, rt.fence_worker, "undo", undo, 0)
    call(manager, rt.approve, "expired", actor, intent, server_ms())
    with pytest.raises(HTTPException) as expired:
        call(actor, rt.consume, "expired", intent)
    assert expired.value.detail == "approval_inactive"

    from contextlib import contextmanager

    @contextmanager
    def transaction():
        with db.begin() as conn:
            ctx = Context(conn, org, actor, "agent", ["verify"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            yield ctx

    for outcome in ("rejected", "confirmed"):
        name = "delivery-" + outcome
        call(manager, rt.approve, name, actor, intent, expires)
        operation = call(actor, rt.consume, name, intent)
        epoch = call(actor, rt.fence_worker, name, intent, 0)
        deliveries = []

        def lost_reply(attempt, operation=operation, outcome=outcome, deliveries=deliveries):
            # The second connection must see the durable reservation before I/O.
            with transaction() as other:
                assert other.get("verify_attempt", operation)["body"] == attempt
            deliveries.append(provider.sign(rt.proof_bytes(attempt, outcome)))
            raise TimeoutError

        with pytest.raises(TimeoutError):
            rt.dispatch_once(transaction, name, intent, epoch, lost_reply)
        with pytest.raises(HTTPException):
            rt.dispatch_once(transaction, name, intent, epoch, lost_reply)
        assert len(deliveries) == 1
        decision = call(manager, rt.reconcile, operation, outcome, deliveries[0])
        assert decision["state"] == outcome
        assert call(manager, rt.reconcile, operation, outcome, deliveries[0]) == decision
