"""Run an approved booking through AIS, lose the network reply and recover its signed outcome."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import ExitStack, closing, contextmanager
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
ITEM = "room-booking"
POOL = "booking-budget"


def child_env():
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "LD_LIBRARY_PATH"}
    }
    # In a split distribution, the client SDK can be in a separate extracted directory.
    try:
        import ais_client
    except ModuleNotFoundError:
        env["PYTHONPATH"] = str(ROOT / "sdk/python")
    else:
        env["PYTHONPATH"] = str(Path(ais_client.__file__).resolve().parents[1])
    return env


def require_identity(client, organization, role, modules, key_id):
    """Confirm the current scoped credential through the API before accessing evidence."""
    identity = client.capabilities()
    if (
        identity["organization"] != organization
        or identity["role"] != role
        or set(identity["modules"]) != set(modules)
        or identity["key_id"] != key_id
    ):
        raise ValueError("Unexpected process identity")


def claim(endpoint, key, job):
    # The producer has only its agent credential. Exercise actual MCP stdio.
    params = {
        "name": "ais_record_event",
        "arguments": {
            "event": {
                "job_id": job,
                "event_id": "claim",
                "data": {"items": [{"item": ITEM, "status": "success"}]},
            }
        },
    }
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "ais-booking-demo", "version": "1"},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/call", "params": params},
    ]
    completed = subprocess.run(
        [sys.executable, "-m", "ais_client.mcp"],
        text=True,
        capture_output=True,
        timeout=30,
        env=child_env() | {"AIS_API_URL": endpoint, "AIS_API_KEY": key},
        check=True,
        input="".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages),
    )
    init, reply = map(json.loads, completed.stdout.splitlines())
    if not init["result"]["capabilities"]["tools"] or reply["result"]["isError"]:
        raise RuntimeError("Producer MCP claim failed")


def observe(config):
    from ais_client import Client
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    attempt = config["attempt"]
    uri = Path(config["ledger"]).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        records = db.execute("SELECT operation, applied, proof FROM receipts").fetchall()
        usage_row = db.execute(
            "SELECT proof, signature FROM usage WHERE operation=?", (attempt["operation"],)
        ).fetchone()
    if usage_row is None:
        raise ValueError("Missing usage receipt")
    usage, signature = usage_row
    if len(records) != 1 or records[0][:2] != (attempt["operation"], 1):
        raise ValueError("No matching committed booking")
    proof = json.loads(records[0][2])
    if proof["outcome"] != "confirmed" or attempt["intent"]["provider_key"] != config["pin"]:
        raise ValueError("Provider binding mismatch")
    evidence = json.dumps(
        ["ais.provider.v1", attempt, proof["outcome"]],
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(config["pin"]))
    key.verify(bytes.fromhex(proof["signature"]), evidence)
    receipt = json.loads(usage)
    key.verify(
        bytes.fromhex(signature),
        json.dumps(
            ["ais.economics.receipt.v1", receipt],
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode(),
    )
    if (receipt["operation"], receipt["scope"], receipt["pool"], receipt["outcome"]) != (
        attempt["operation"],
        attempt["binding"],
        POOL,
        "charged",
    ):
        raise ValueError("Usage binding mismatch")
    if (
        attempt["intent"]["parameters"].get("job") != config["job"]
        or receipt["org"] != attempt["organization"]
        or receipt["provider"] != attempt["intent"]["provider"]
        or receipt["unit"] != "DEMO-credit-v1"
        or receipt["final"] is not True
        or type(receipt["amount"]) is not int
        or not 0 <= receipt["amount"] <= 10
    ):
        raise ValueError("Observation scope mismatch")
    if (
        attempt["organization"] != config["organization"]
        or attempt["state"] != "unknown"
        or attempt["intent"].get("action") != "book"
        or attempt["intent"].get("target") != "room"
        or receipt.get("usage_id") != config["quote_id"]
    ):
        raise ValueError("Observation scope mismatch")
    with Client(config["endpoint"], config["key"]) as client:
        require_identity(
            client, config["organization"], "observer", ["coverage"], config["observer"]
        )
        client.record(
            {
                "job_id": config["job"],
                "event_id": "receipt",
                "data": {
                    "items": [
                        {"item": ITEM, "status": "success", "sha256": sha256(evidence).hexdigest()}
                    ]
                },
            }
        )
    return {"effect": proof, "usage": receipt, "usage_signature": signature}


def recovery_checkpoint(transfer, config):
    """Validate the declared read-only checkpoint. This does not authorize an external action."""
    manifest = transfer["manifest"]
    canonical = json.dumps(
        manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    if (
        transfer["manifest_sha256"] != config["manifest_sha256"]
        or sha256(canonical).hexdigest() != config["manifest_sha256"]
        or transfer["canonical_json"].encode() != canonical
    ):
        raise ValueError("Transfer changed")
    if (
        manifest["goal"] != "Reconcile the uncertain booking"
        or manifest["dependencies"] != {"attempt": [], "reconcile": ["attempt"]}
        or manifest["completed"] != ["attempt"]
        or transfer["plan"]["ready"] != ["reconcile"]
        or transfer["plan"]["required_results"] != ["attempt"]
        or transfer["reusable"]
    ):
        raise ValueError("Unexpected continuation")
    checkpoint = config["checkpoint"].encode()
    if sha256(checkpoint).hexdigest() != manifest["artifacts"]["attempt"]:
        raise ValueError("Checkpoint changed")
    attempt = json.loads(checkpoint)
    if (
        attempt["organization"] != config["organization"]
        or attempt["operation"] != config["operation"]
        or attempt["state"] != "unknown"
        or attempt["intent"]["parameters"].get("job") != config["job"]
    ):
        raise ValueError("Checkpoint scope mismatch")
    return attempt


def resume(config):
    """A new agent reads the saved mission and claims the released recovery task."""
    from ais_client import Client

    with (
        Client(config["endpoint"], config["reader_key"]) as reader,
        Client(config["endpoint"], config["key"]) as client,
    ):
        require_identity(reader, config["organization"], "reader", ["transfers"], config["reader"])
        require_identity(client, config["organization"], "agent", ["sync"], config["replacement"])
        transfer = reader.transfers.get(config["transfer"])
        attempt = recovery_checkpoint(transfer, config)
        task = {"workspace": config["workspace"], "task": "recover", "revision": 1}
        current = client.sync_task_status(config["workspace"], "recover")
        if (
            current["input_sha256"] != sha256(config["job"].encode()).hexdigest()
            or current["revision"] != 1
        ):
            raise ValueError("Recovery task scope mismatch")
        lease = client.sync("claim_task", request_id="replacement-claim", **task)
        if lease["epoch"] <= config["old_epoch"]:
            raise ValueError("Recovery lease was not fenced")
        # Inspect the external receipt only after the new task claim. The claim grants
        # workflow ownership, not authority to execute or repeat the booking.
        require_identity(reader, config["organization"], "reader", ["transfers"], config["reader"])
        with closing(sqlite3.connect(Path(config["ledger"]).as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute(
                "SELECT proof FROM receipts WHERE operation=?", (attempt["operation"],)
            ).fetchone()
        if row is None:
            raise ValueError("Missing external effect receipt")
        result = sha256(row[0].encode()).hexdigest()
        client.sync(
            "submit_result",
            request_id="replacement-result",
            **task,
            epoch=lease["epoch"],
            result_sha256=result,
        )
        client.sync("request_review", request_id="replacement-review", **task, epoch=lease["epoch"])
        return {"epoch": lease["epoch"], "transfer": transfer["manifest_sha256"], "result": result}


def run():
    import httpx
    from fastapi import HTTPException
    from sqlalchemy import text

    from demos.loopback import local_server
    from integrations.verify.cooperative import Connector, Provider
    from integrations.verify.recovery import RecoveryAuthority

    started = perf_counter()
    with local_server() as endpoint, ExitStack() as stack:
        from backend.core import Context, digest, engine, issue, revoke
        from backend.modules import agent_economics as economics
        from backend.modules import runtime

        try:
            from ais_client import Client
        except ModuleNotFoundError as exc:
            if exc.name != "ais_client":
                raise
            from sdk.python.ais_client import Client

        org = uuid4().hex

        def identity(role, scopes):
            kid, key = issue(org, role, scopes)
            stack.callback(revoke, kid)
            return kid, key

        manager, manager_key = identity(
            "manager", ["verify", "coverage", "contracts", "economics", "sync", "transfers"]
        )
        actor, agent_key = identity("agent", ["verify", "coverage", "economics", "sync"])
        replacement, replacement_key = identity("agent", ["sync"])
        reader, reader_key = identity("reader", ["transfers"])
        reviewer, reviewer_key = identity("reviewer", ["sync"])
        observer, observer_key = identity("observer", ["coverage"])

        @contextmanager
        def transaction(key=agent_key):
            with engine.begin() as conn:
                row = (
                    conn.execute(
                        text("SELECT * FROM api_keys WHERE digest=:digest AND NOT revoked"),
                        {"digest": digest(key)},
                    )
                    .mappings()
                    .one()
                )
                ctx = Context(conn, row["org"], row["id"], row["role"], row["modules"])
                ctx.sql("SELECT set_config('suite.org',:org,true)")
                yield ctx

        client = stack.enter_context(Client(endpoint, manager_key))
        job = client.create_mission(
            {"items": {ITEM: 1}, "name": "Recover a booking", "critical": [ITEM]},
            {"minimum_coverage": "1"},
        )["id"]
        workspace = client.sync(
            "create_workspace", request_id="workspace", members=[actor, replacement, reviewer]
        )["workspace"]
        task = {"workspace": workspace, "task": "recover", "revision": 1}
        client.sync(
            "add_task",
            request_id="add",
            workspace=workspace,
            task="recover",
            input_sha256=sha256(job.encode()).hexdigest(),
        )
        first = stack.enter_context(Client(endpoint, agent_key))
        old_epoch = first.sync("claim_task", request_id="first-claim", **task)["epoch"]
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        ledger, fence = root / "effects.sqlite", root / "authority.sqlite"
        expected = {
            "action": "book",
            "target": "room",
            "version": "v1",
            "policy": "a" * 64,
            "provider": "calendar",
            "parameters": {"job": job, "days": 1},
        }
        token = uuid4().hex
        claim(endpoint, agent_key, job)
        script = ROOT / "research/validation/t72-c3/provider.py"
        proc = stack.enter_context(
            subprocess.Popen(
                [sys.executable, "-I", str(script)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                env=child_env(),
            )
        )
        stack.callback(lambda: proc.kill() if proc.poll() is None else None)
        config = {
            "ledger": str(ledger),
            "token": token,
            "org": org,
            "actor": actor,
            "expected": expected,
            "fault": "after",
            "skew_ms": 0,
            "permitted": True,
            "authority": str(fence),
            "authority_org": org,
            "funded": True,
        }
        proc.stdin.write(json.dumps(config) + "\n")
        proc.stdin.flush()
        port, pin = json.loads(proc.stdout.readline())
        intent = runtime.Intent(**expected, provider_key=pin)
        authority = RecoveryAuthority.provision(
            fence, org, 1, intent.policy, intent.provider, pin, actors=[actor], approvers=[manager]
        )
        authority.open()
        provider = Provider(
            "calendar",
            pin,
            intent.policy,
            "v1",
            "book",
            "room",
            f"http://127.0.0.1:{port}/apply",
            economic_pool=POOL,
        )
        connector = Connector([provider], credential=token, recovery_guard=authority)
        with transaction(manager_key) as ctx:
            now = ctx.sql(
                "SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint"
            ).scalar_one()
            binding = connector.approve(ctx, job, actor, intent, now + 60000)
            economics.open_reservations(ctx, POOL, 100, pin, intent.provider)
        with transaction() as ctx:
            op = runtime.consume(ctx, job, intent)
            epoch = runtime.fence_worker(ctx, job, intent, 0)
        proc.stdin.write(
            json.dumps({"operation": op, "scope": binding, "expires_ms": now + 60000}) + "\n"
        )
        proc.stdin.flush()
        quote, quote_signature = json.loads(proc.stdout.readline())
        proc.stdin.close()
        with transaction() as ctx:
            economics.reserve_credits(ctx, POOL, quote, quote_signature)
        try:
            connector.dispatch(transaction, job, intent, epoch)
        except httpx.TransportError:
            if proc.wait(timeout=10) != 42:
                raise RuntimeError("Provider failed outside the chosen crash boundary") from None
        else:
            raise RuntimeError("Expected provider crash after commit")
        with transaction() as ctx:
            if ctx.get("verify_operation", op)["body"]["state"] != "unknown":
                raise RuntimeError("Uncertain operation lost")
            attempt = ctx.get("verify_attempt", op)["body"]
            pending = economics.reservation_balance(ctx, POOL)
            if pending["held"] != 10 or pending["spent"] != 0:
                raise RuntimeError("Unknown economic exposure was released")
        try:
            connector.dispatch(transaction, job, intent, epoch)
        except HTTPException as exc:
            if (exc.status_code, exc.detail) != (409, "operation_unavailable"):
                raise
        else:
            raise RuntimeError("Duplicate dispatch admitted")

        first.sync("release_task", request_id="release", epoch=old_epoch, **task)
        checkpoint = json.dumps(attempt, sort_keys=True, separators=(",", ":")).encode()
        transfer = client.transfers.export(
            {
                "goal": "Reconcile the uncertain booking",
                "dependencies": {"attempt": [], "reconcile": ["attempt"]},
                "completed": ["attempt"],
                "artifacts": {"attempt": sha256(checkpoint).hexdigest()},
            }
        )
        handoff = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--resume"],
            env=child_env(),
            input=json.dumps(
                {
                    "endpoint": endpoint,
                    "key": replacement_key,
                    "workspace": workspace,
                    "transfer": transfer["id"],
                    "manifest_sha256": transfer["manifest_sha256"],
                    "old_epoch": old_epoch,
                    "reader_key": reader_key,
                    "reader": reader,
                    "replacement": replacement,
                    "organization": org,
                    "operation": op,
                    "job": job,
                    "checkpoint": checkpoint.decode(),
                    "ledger": str(ledger),
                }
            ),
            text=True,
            stdout=subprocess.PIPE,
            check=True,
            timeout=30,
        )
        recovered = json.loads(handoff.stdout)
        new_epoch = recovered["epoch"]
        completed = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--observe"],
            env=child_env(),
            input=json.dumps(
                {
                    "endpoint": endpoint,
                    "key": observer_key,
                    "job": job,
                    "ledger": str(ledger),
                    "attempt": attempt,
                    "pin": pin,
                    "observer": observer,
                    "organization": org,
                    "quote_id": quote["quote_id"],
                }
            ),
            text=True,
            capture_output=True,
            check=True,
            timeout=30,
        )
        observed = json.loads(completed.stdout)
        proof = observed["effect"]
        result = sha256(json.dumps(proof).encode()).hexdigest()
        if result != recovered["result"]:
            raise RuntimeError("Recovered receipt did not match independent observation")
        with Client(endpoint, reviewer_key) as review:
            reviewed = review.sync(
                "review",
                request_id="review",
                **task,
                epoch=new_epoch,
                result_sha256=result,
                verdict="approve",
            )
            if reviewed["state"] != "reviewed":
                raise RuntimeError("Recovery review failed")
        with transaction(manager_key) as ctx:
            final = runtime.reconcile(ctx, op, proof["outcome"], bytes.fromhex(proof["signature"]))
            economics.settle_reservation(ctx, POOL, observed["usage"], observed["usage_signature"])
            rebuilt = economics.rebuild_reservations(ctx, POOL)
            balance = rebuilt["balance"]
            if not rebuilt["projection_matches"] or (
                balance["free"],
                balance["held"],
                balance["spent"],
            ) != (93, 0, 7):
                raise RuntimeError("Economic settlement or reconstruction failed")
        authority.finish(authority.ticket_for(op), proof["outcome"], proof["signature"])
        client.close_job(job)
        decision = client.report(job)["decision"]
        replay = client.replay(job)["matches"]
        if final["state"] != "confirmed" or decision != "accept" or not replay:
            raise RuntimeError("Mission and signed provider outcome disagree")
        return {
            "job": job,
            "operation": op,
            "after_disconnect": "unknown",
            "final": final["state"],
            "external_bookings": 1,
            "blocked_resends": 1,
            "contract": decision,
            "replay": replay,
            "credits_held_after_disconnect": pending["held"],
            "credits_spent": balance["spent"],
            "credits_free": balance["free"],
            "journal_rebuild": rebuilt["projection_matches"],
            "transfer": transfer["id"],
            "sync_epochs": [old_epoch, new_epoch],
            "sync_state": reviewed["state"],
            "elapsed_ms": round((perf_counter() - started) * 1000),
        }


if __name__ == "__main__":
    if sys.argv[1:] == ["--observe"]:
        print(json.dumps(observe(json.load(sys.stdin))))
    elif sys.argv[1:] == ["--resume"]:
        print(json.dumps(resume(json.load(sys.stdin))))
    else:
        import argparse

        cli = argparse.ArgumentParser(description=__doc__)
        cli.add_argument(
            "--migrate", action="store_true", help="Upgrade the local test database first"
        )
        if cli.parse_args().migrate:
            from alembic import command
            from alembic.config import Config

            from demos.loopback import test_database

            test_database()
            os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
            command.upgrade(Config("alembic.ini"), "head")
        print(json.dumps(run(), indent=2))
