"""Verify over real loopback HTTP. Synthetic tenants and a separate durable ledger."""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

from integrations.verify.cooperative import Connector, Provider
from integrations.verify.recovery import RecoveryAuthority


@pytest.mark.parametrize(
    "fault",
    [
        "none",
        "before",
        "after",
        "expired",
        "revoked",
        "version",
        "policy",
        "actor",
        "org",
        "funded_expired",
        "funded_bad_header",
    ],
)
def test_provider_boundary(db, tmp_path, fault, monkeypatch):
    from backend.core import Context, issue
    from backend.modules import agent_economics as econ
    from backend.modules import runtime as rt

    funded = fault.startswith("funded_")
    grants = ["verify", "economics"] if funded else ["verify"]
    org = uuid4().hex
    manager = issue(org, "manager", grants)[0]
    actor = issue(org, "agent", grants)[0]
    ledger = tmp_path / "provider.sqlite"
    expected = {
        "action": "book",
        "target": "room",
        "version": "v1",
        "policy": "a" * 64,
        "provider": "calendar",
        "parameters": {"days": 1},
    }
    token = uuid4().hex
    config = {
        "ledger": str(ledger),
        "token": token,
        "org": org,
        "actor": actor,
        "expected": expected.copy(),
        "fault": fault,
        "skew_ms": 120000 if fault == "expired" else 0,
        "permitted": fault != "revoked",
        "authority": str(tmp_path / "authority.sqlite"),
        "authority_org": org,
        "funded": funded,
    }
    if fault == "funded_expired":
        config["skew_ms"] = 40000
    if fault in ("version", "policy"):
        config["expected"][fault] = "changed"
    if fault in ("actor", "org"):
        config[fault] = uuid4().hex

    @contextmanager
    def transaction(who=actor):
        with db.begin() as conn:
            ctx = Context(conn, org, who, "manager" if who == manager else "agent", grants)
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            yield ctx

    script = Path(__file__).resolve().parents[2] / "research/validation/t72-c3/provider.py"
    proc = subprocess.Popen(
        [sys.executable, "-I", str(script)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env={
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH"}
        },
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        proc.stdin.write(json.dumps(config) + "\n")
        proc.stdin.flush()
        if not funded:
            proc.stdin.close()
        port, key = json.loads(proc.stdout.readline())
        intent = rt.Intent(**expected, provider_key=key)
        entry = Provider(
            "calendar",
            key,
            intent.policy,
            "v1",
            "book",
            "room",
            f"http://127.0.0.1:{port}/apply",
            economic_pool="booking-budget" if funded else None,
        )
        authority = RecoveryAuthority.provision(
            tmp_path / "authority.sqlite",
            org,
            1,
            intent.policy,
            intent.provider,
            intent.provider_key,
            actors=[actor],
            approvers=[manager],
        )
        authority.open()
        connector = Connector([entry], credential=token, recovery_guard=authority)
        with transaction(manager) as ctx:
            expires = (
                ctx.sql(
                    "SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint"
                ).scalar_one()
                + 60000
            )
            binding = connector.approve(ctx, "one", actor, intent, expires)
            if funded:
                econ.open_reservations(ctx, "booking-budget", 100, key, "calendar")
        with transaction() as ctx:
            op = rt.consume(ctx, "one", intent)
            epoch = rt.fence_worker(ctx, "one", intent, 0)
        if funded:
            proc.stdin.write(
                json.dumps({"operation": op, "scope": binding, "expires_ms": expires - 30000})
                + "\n"
            )
            proc.stdin.flush()
            quote, signature = json.loads(proc.stdout.readline())
            proc.stdin.close()
            with transaction() as ctx:
                econ.reserve_credits(ctx, "booking-budget", quote, signature)
        if fault == "funded_bad_header":
            post = httpx.Client.post

            def wrong_header(self, *args, **kwargs):
                kwargs["headers"]["X-AIS-Economic-Quote-Id"] = "unrelated-quote"
                return post(self, *args, **kwargs)

            monkeypatch.setattr(httpx.Client, "post", wrong_header)
            with pytest.raises(httpx.HTTPStatusError) as exc:
                connector.dispatch(transaction, "one", intent, epoch)
            assert exc.value.response.status_code == 409
        elif fault in ("before", "after"):
            with pytest.raises(httpx.TransportError):
                connector.dispatch(transaction, "one", intent, epoch)
        else:
            reply = connector.dispatch(transaction, "one", intent, epoch)
        assert proc.wait(timeout=10) == {"before": 41, "after": 42}.get(fault, 0)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        proc.stdout.close()

    with transaction() as ctx:
        assert ctx.get("verify_operation", op)["body"]["state"] == "unknown"
        if funded:
            assert econ.reservation_balance(ctx, "booking-budget")["held"] == 10
    with pytest.raises(HTTPException) as exc:
        connector.dispatch(transaction, "one", intent, epoch)
    assert exc.value.status_code == 409
    with sqlite3.connect(ledger) as external:
        records = external.execute("SELECT operation,applied,proof FROM receipts").fetchall()
        usage = external.execute("SELECT proof,signature FROM usage").fetchall()
    external.close()
    if fault in ("before", "funded_bad_header"):
        assert records == []
        assert usage == []
        return
    applied = fault in ("none", "after")
    assert len(records) == 1 and records[0][:2] == (op, int(applied))
    proof = json.loads(records[0][2])
    if fault != "after":
        assert proof == reply
    expected_state = "confirmed" if applied else "rejected"
    assert proof["outcome"] == expected_state
    for _ in range(2):
        with transaction(manager) as ctx:
            result = rt.reconcile(ctx, op, expected_state, bytes.fromhex(proof["signature"]))
            assert result["state"] == expected_state
    if funded:
        [(receipt, signature)] = usage
        receipt = json.loads(receipt)
        assert receipt["outcome"] == "no_effect_final" and receipt["amount"] == 0
        with transaction(manager) as ctx:
            econ.settle_reservation(ctx, "booking-budget", receipt, signature)
            balance = econ.reservation_balance(ctx, "booking-budget")
            assert (balance["free"], balance["held"], balance["spent"]) == (100, 0, 0)
