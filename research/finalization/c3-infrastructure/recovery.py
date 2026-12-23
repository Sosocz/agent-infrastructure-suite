"""Local AIS registry restore experiment. Synthetic databases only, no pg_dump substitute."""

import io
import json
import os
import subprocess
import sys
import time
from graphlib import TopologicalSorter
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

ROOT = Path.cwd()
PRIVATE = ROOT / ".local/c3-astra"


def admin(database="postgres"):
    assert (
        database == "postgres"
        or database.startswith("ais_c3_astra_")
        and database.endswith("_test")
    )
    return psycopg.connect(
        host="127.0.0.1",
        port=55973,
        user="t72",
        password=(ROOT / ".local/c3-t72/private").read_text(),
        dbname=database,
        connect_timeout=4,
        autocommit=True,
    )


def child(database, mode, state):
    u = make_url((PRIVATE / "db.url").read_text()).set(database=database)
    env = dict(os.environ, DATABASE_URL=u.render_as_string(hide_password=False))
    run = subprocess.run(
        [sys.executable, __file__, mode, str(state)],
        env=env,
        check=False,
        text=True,
        capture_output=True,
        timeout=60,
    )
    if run.returncode:
        # Keep child output private, only the terminal assertion is reported.
        (state.parent / (mode + ".stderr")).write_text(run.stderr)
        raise RuntimeError(run.stderr.splitlines()[-1])
    return json.loads(run.stdout)


def seed(file):
    from ais_client import Client
    from alembic import command
    from alembic.config import Config
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from fastapi.testclient import TestClient

    from backend.core import Context, engine, issue, revoke
    from backend.main import app
    from backend.modules import runtime as rt
    from integrations.transfer.capture import capture, fingerprint
    from integrations.transfer.evidence import policy_digest
    from integrations.transfer.resume import run_index
    from tests.api.test_capture import BASE
    from tests.api.test_sdk_products import URL, Bridge

    command.upgrade(Config("alembic.ini"), "head")
    org = uuid4().hex
    manager, mkey = issue(org, "manager", ["verify", "sync", "transfers", "economics"])
    actor, akey = issue(org, "agent", ["verify", "sync", "economics"])
    reader, rkey = issue(org, "agent", ["sync"])
    retired, oldkey = issue(org, "agent", ["sync"])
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

    def tx(who, fn, *args):
        with engine.begin() as conn:
            ctx = Context(
                conn, org, who, "manager" if who == manager else "agent", ["verify", "economics"]
            )
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            return fn(ctx, *args)

    with engine.connect() as c:
        expiry = (
            c.exec_driver_sql(
                "SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint"
            ).scalar_one()
            + 600000
        )
    from backend.modules import agent_economics as econ

    tx(manager, econ.open_reservations, "credits", 100, intent.provider_key, intent.provider)
    quote = {
        "org": org,
        "pool": "credits",
        "operation": "credit-op",
        "actor": actor,
        "provider": intent.provider,
        "scope": intent.policy,
        "unit": "DEMO-credit-v1",
        "bound": 70,
        "expires_ms": expiry,
        "quote_id": "quote",
    }
    signature_q = provider.sign(
        json.dumps(
            ["ais.economics.bound.v1", quote], sort_keys=True, separators=(",", ":")
        ).encode()
    ).hex()
    tx(actor, econ.reserve_credits, "credits", quote, signature_q)
    tx(actor, econ.mark_possible_effect, "credits", "credit-op")
    tx(manager, rt.approve, "held", actor, intent, expiry)
    operation = tx(actor, rt.consume, "held", intent)
    epoch = tx(actor, rt.fence_worker, "held", intent, 0)
    before_marker = os.environ.get("AIS_C3_BACKUP_POINT") == "prepared"
    attempt = None if before_marker else tx(actor, rt.reserve_send, "held", intent, epoch)
    signature = None if before_marker else provider.sign(rt.proof_bytes(attempt, "confirmed")).hex()
    root = file.parent / "snapshot"
    root.mkdir()
    for name in ("left.txt", "right.txt", "calc.py", "rule.txt", "tool.txt"):
        (root / name).write_text("one two")
    tasks = {
        k: dict(BASE, inputs=[k + ".txt"], artifact=k + ".index.json") for k in ("left", "right")
    }
    trace = run_index(root, tasks)
    plan = {"tasks": tasks, "goal": "restore"}
    goals = {k: {"weight": 1, "alternatives": [[k]]} for k in tasks}
    with TestClient(app) as web:

        def sync(key, op, **kwargs):
            return (
                web.post(
                    "/v1/sync",
                    headers={"X-API-Key": key},
                    json={"op": op, "request_id": uuid4().hex, **kwargs},
                )
                .raise_for_status()
                .json()
            )

        ws = sync(mkey, "create_workspace", members=[actor, reader, retired])["workspace"]
        held = sync(akey, "reserve", workspace=ws, resources=["resume"], lease_seconds=3600)
        renew = sync(
            akey,
            "reserve",
            workspace=ws,
            resources=["resume"],
            epochs={"resume": 1},
            lease_seconds=3600,
        )
        first = sync(akey, "send_message", workspace=ws, to=reader, text="one")
        second = sync(akey, "send_message", workspace=ws, to=reader, text="two")
        box = (
            web.get("/v1/sync/" + ws + "/inbox", headers={"X-API-Key": rkey})
            .raise_for_status()
            .json()
        )
        first, second = box["messages"]
        sync(rkey, "ack", workspace=ws, seq=first["seq"])
        with Client(URL, mkey, transport=Bridge(web)) as client:
            receipt = client.transfers.export(capture(root, plan).manifest)
        revoke(retired)
    data = {
        "org": org,
        "manager": manager,
        "mkey": mkey,
        "actor": actor,
        "akey": akey,
        "reader": reader,
        "rkey": rkey,
        "oldkey": oldkey,
        "intent": intent.model_dump(),
        "signature": signature,
        "operation": operation,
        "epoch": epoch,
        "attempt": attempt,
        "workspace": ws,
        "renew": renew,
        "first": first,
        "second": second,
        "held": held,
        "trace": trace,
        "plan": plan,
        "goals": goals,
        "transfer": receipt,
        "pin": {"trace": fingerprint(trace), "policy": policy_digest(goals, [])},
    }
    data["before_marker"] = before_marker
    if before_marker:
        # Private fixture key stays outside the copied PostgreSQL image.
        (file.parent / "provider.private").write_bytes(provider.private_bytes_raw())
    file.write_text(json.dumps(data))
    print(json.dumps({"seeded": True}))


def verify(file):
    from ais_client import Client
    from fastapi import HTTPException
    from fastapi.testclient import TestClient

    from backend.core import Context, engine
    from backend.main import app
    from backend.modules import runtime as rt
    from integrations.transfer.resume import resume_index
    from tests.api.test_sdk_products import URL, Bridge

    s = json.loads(file.read_text())

    def tx(who, fn, *args):
        with engine.begin() as c:
            ctx = Context(
                c,
                s["org"],
                s[who],
                "manager" if who == "manager" else "agent",
                ["verify", "economics"],
            )
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            return fn(ctx, *args)

    from backend.modules import agent_economics as econ

    rebuilt = tx("manager", econ.rebuild_reservations, "credits")
    assert rebuilt["projection_matches"] and rebuilt["balance"]["held"] == 70
    assert tx("actor", econ.cancel_reservation, "credits", "credit-op")["state"] == "unknown"
    if s.get("before_marker"):
        from contextlib import contextmanager

        from integrations.verify.cooperative import Connector, Provider
        from integrations.verify.recovery import RecoveryAuthority, RecoveryRefused

        authority = RecoveryAuthority(file.parent / "anchor.sqlite", s["org"], 1)

        @contextmanager
        def transaction():
            with engine.begin() as conn:
                ctx = Context(conn, s["org"], s["actor"], "agent", ["verify"])
                ctx.sql("SELECT set_config('suite.org',:org,true)")
                yield ctx

        i = rt.Intent(**s["intent"])
        connector = Connector(
            [
                Provider(
                    i.provider,
                    i.provider_key,
                    i.policy,
                    i.version,
                    i.action,
                    i.target,
                    "http://127.0.0.1:9/apply",
                )
            ],
            credential="fixture",
            recovery_guard=authority,
        )
        with transaction() as ctx:
            assert ctx.get("verify_operation", s["operation"])["body"]["state"] == "ready"
        try:
            connector.dispatch(transaction, "held", i, s["epoch"])
        except RecoveryRefused as error:
            assert "already admitted" in str(error)
        else:
            raise AssertionError("restored pre-send image bypassed independent tombstone")
        assert json.loads((file.parent / "provider-effect.json").read_text())["count"] == 1
    assert (
        tx("actor", lambda ctx: ctx.get("verify_operation", s["operation"])["body"])["state"]
        == "unknown"
    )
    intent = rt.Intent(**s["intent"])
    try:
        tx("actor", rt.reserve_send, "held", intent, s["epoch"])
    except HTTPException as e:
        assert e.status_code == 409
    else:
        raise AssertionError("restored operation permitted duplicate I/O")
    for _ in range(2):
        assert (
            tx("manager", rt.reconcile, s["operation"], "confirmed", bytes.fromhex(s["signature"]))[
                "state"
            ]
            == "confirmed"
        )
    with TestClient(app) as web:

        def get(key, tail):
            return web.get("/v1/sync/" + s["workspace"] + "/" + tail, headers={"X-API-Key": key})

        assert get(s["oldkey"], "inbox").status_code == 401
        inbox = get(s["rkey"], "inbox").raise_for_status().json()
        assert [x["text"] for x in inbox["messages"]] == ["two"]
        reservations = get(s["akey"], "reservations").raise_for_status().json()["reservations"]
        assert reservations[0]["epoch"] == 2
        response = web.post(
            "/v1/sync",
            headers={"X-API-Key": s["akey"]},
            json={
                "op": "release",
                "request_id": uuid4().hex,
                "workspace": s["workspace"],
                "resources": ["resume"],
                "epochs": {"resume": 1},
            },
        )
        assert response.status_code == 409
        response = web.post(
            "/v1/sync",
            headers={"X-API-Key": s["akey"]},
            json={
                "op": "send_message",
                "request_id": uuid4().hex,
                "workspace": s["workspace"],
                "to": s["reader"],
                "text": "three",
            },
        )
        response.raise_for_status()
        assert get(s["rkey"], "inbox").json()["messages"][-1]["seq"] > s["second"]["seq"]
        with Client(URL, s["mkey"], transport=Bridge(web)) as client:
            grant = s["pin"] | {
                "allowed": set(s["plan"]["tasks"]),
                "revision": s["transfer"]["manifest_sha256"],
                "transfer": s["transfer"]["id"],
            }
            result = resume_index(
                client,
                file.parent / "snapshot",
                s["plan"],
                s["trace"],
                lambda: grant,
                s["goals"],
                [],
                8192,
            )
            assert result["words"] == 4 and result["sources"] == 2
    with engine.connect() as c:
        c.exec_driver_sql("SELECT set_config('suite.org',%s,true)", (uuid4().hex,))
        assert not c.exec_driver_sql("SELECT 1 FROM resources").first()
    print(
        json.dumps(
            {
                "unknown_retained": True,
                "economic_exposure_retained": True,
                "economic_projection_rebuilt": True,
                "no_resend": True,
                "signed_reconcile": True,
                "revocation_retained": True,
                "unread_preserved": True,
                "stale_rejected": True,
                "sequence_advanced": True,
                "transfer_resumed": True,
                "foreign_tenant_empty": True,
            }
        )
    )


def main():
    source = "ais_c3_astra_test"
    target = "ais_c3_astra_restore_" + uuid4().hex[:8] + "_test"
    folder = PRIVATE / uuid4().hex
    folder.mkdir()
    state = folder / "state.json"
    assert make_url((PRIVATE / "db.url").read_text()).database == source
    child(source, "seed", state)
    with admin() as c:
        c.execute(sql.SQL("CREATE DATABASE {} OWNER c3_astra").format(sql.Identifier(target)))
    child(target, "migrate", state)
    start = time.perf_counter_ns()
    artifacts = {}
    sequences = {}
    with admin(source) as source_conn, source_conn.transaction():
        source_conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        tables = {
            x[0]: set()
            for x in source_conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version'"
            )
        }
        for a, b in source_conn.execute(
            "SELECT conrelid::regclass::text,confrelid::regclass::text FROM pg_constraint WHERE contype='f'"
        ):
            if a in tables and b in tables:
                tables[a].add(b)
        for table in TopologicalSorter(tables).static_order():
            data = io.BytesIO()
            with source_conn.cursor().copy(
                sql.SQL(
                    "COPY (SELECT * FROM {} AS t ORDER BY to_jsonb(t)::text) TO STDOUT WITH (FORMAT binary)"
                ).format(sql.Identifier(table))
            ) as copy:
                for block in copy:
                    data.write(block)
            artifacts[table] = data.getvalue()
        for (name,) in source_conn.execute(
            "SELECT sequencename FROM pg_sequences WHERE schemaname='public'"
        ):
            sequences[name] = source_conn.execute(
                sql.SQL("SELECT last_value,is_called FROM {}").format(
                    sql.Identifier("public", name)
                )
            ).fetchone()
    export_ms = (time.perf_counter_ns() - start) / 1e6
    if os.environ.get("AIS_C3_BACKUP_POINT") == "prepared":
        child(source, "effect", state)
    restore_start = time.perf_counter_ns()
    with admin(target) as target_conn, target_conn.transaction():
        for table, data in artifacts.items():
            with target_conn.cursor().copy(
                sql.SQL("COPY {} FROM STDIN WITH (FORMAT binary)").format(sql.Identifier(table))
            ) as copy:
                copy.write(data)
        # COPY does not advance either identity or legacy owned sequences.
        for name, (value, called) in sequences.items():
            target_conn.execute(
                "SELECT setval(%s::regclass,%s,%s)", ("public." + name, value, called)
            )
        for table, data in artifacts.items():
            with target_conn.cursor().copy(
                sql.SQL(
                    "COPY (SELECT * FROM {} AS t ORDER BY to_jsonb(t)::text) TO STDOUT WITH (FORMAT binary)"
                ).format(sql.Identifier(table))
            ) as copy:
                assert b"".join(copy) == data, table
    copy_ms = (time.perf_counter_ns() - restore_start) / 1e6
    result = child(target, "verify", state)
    observed_recovery_ms = (time.perf_counter_ns() - restore_start) / 1e6
    output = {
        "source": source,
        "target": target,
        "version": "PG17 binary COPY fixture",
        "tables": len(artifacts),
        "bytes": sum(map(len, artifacts.values())),
        "export_ms": export_ms,
        "restore_copy_ms": copy_ms,
        "verification_and_restore_ms": observed_recovery_ms,
        "sha256": {k: sha256(v).hexdigest() for k, v in artifacts.items()},
        "checks": result,
        "sequence_watermarks": sequences,
    }
    output["backup_point"] = os.environ.get("AIS_C3_BACKUP_POINT", "unknown")
    output["rollback_tombstone_blocked"] = os.environ.get("AIS_C3_BACKUP_POINT") == "prepared"
    with (Path(__file__).parent / ("recovery-" + output["backup_point"] + "-0009.json")).open(
        "x"
    ) as f:
        json.dump(output, f, indent=2)
    print(json.dumps(result))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    elif sys.argv[1] == "seed":
        seed(Path(sys.argv[2]))
    elif sys.argv[1] == "verify":
        verify(Path(sys.argv[2]))
    elif sys.argv[1] == "effect":
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        from backend.core import Context, engine
        from backend.modules import runtime as rt
        from integrations.verify.recovery import RecoveryAuthority

        f = Path(sys.argv[2])
        s = json.loads(f.read_text())
        i = rt.Intent(**s["intent"])
        with engine.begin() as conn:
            ctx = Context(conn, s["org"], s["actor"], "agent", ["verify"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            attempt = rt.reserve_send(ctx, "held", i, s["epoch"])
        authority = RecoveryAuthority.provision(
            f.parent / "anchor.sqlite",
            s["org"],
            1,
            i.policy,
            i.provider,
            i.provider_key,
            actors=[s["actor"]],
            approvers=[s["manager"]],
        )
        authority.open()
        ticket = authority(attempt)
        authority.consume(ticket, attempt)
        # One durable local effect, outside the restored database.
        with (f.parent / "provider-effect.json").open("x") as ledger:
            json.dump({"operation": attempt["operation"], "count": 1}, ledger)
            ledger.flush()
            os.fsync(ledger.fileno())
        signer = Ed25519PrivateKey.from_private_bytes((f.parent / "provider.private").read_bytes())
        s.update(attempt=attempt, signature=signer.sign(rt.proof_bytes(attempt, "confirmed")).hex())
        f.write_text(json.dumps(s))
        print("{}")
    elif sys.argv[1] == "migrate":
        from alembic import command
        from alembic.config import Config

        command.upgrade(Config("alembic.ini"), "head")
        print("{}")
