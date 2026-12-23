"""Exercise the actual API under the restricted operator-provisioned database login."""

import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


def test_runtime_grants_and_booking(db):
    from backend.admin import grant_runtime

    admin = make_url(os.environ["TEST_ADMIN_DATABASE_URL"])
    assert (admin.host, admin.port, admin.database) == (db.url.host, db.url.port, db.url.database)
    role = "ais_runtime_test_" + uuid4().hex[:12]
    password = secrets.token_urlsafe(32)
    with psycopg.connect(
        admin.set(drivername="postgresql").render_as_string(hide_password=False), autocommit=True
    ) as conn:
        conn.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS NOINHERIT "
                "NOCREATEDB NOCREATEROLE NOREPLICATION"
            ).format(sql.Identifier(role), sql.Literal(password))
        )
    with db.begin() as conn:
        with pytest.raises(ValueError, match="dedicated_unprivileged_runtime"):
            grant_runtime(conn, db.url.username)
        assert grant_runtime(conn, role)["runtime_grants"] == "applied"
        grant_runtime(conn, role)
    url = db.url.set(username=role, password=password)
    runtime = create_engine(url, hide_parameters=True)
    try:
        with runtime.connect() as conn:
            assert conn.exec_driver_sql("SELECT current_user").scalar_one() == role
            for table in ("resources", "events", "sync_events", "issuer_keys", "alembic_version"):
                assert not conn.exec_driver_sql(
                    "SELECT has_table_privilege(current_user, %s, 'TRUNCATE,TRIGGER')", (table,)
                ).scalar_one()
            for table in ("events", "sync_events", "issuer_keys", "alembic_version"):
                assert not conn.exec_driver_sql(
                    "SELECT has_any_column_privilege(current_user, %s, 'UPDATE')", (table,)
                ).scalar_one()
    finally:
        runtime.dispose()
    # Separate interpreter ensures every imported API module uses this login.
    env = os.environ | {
        "DATABASE_URL": url.render_as_string(hide_password=False),
        "TEST_DATABASE_URL": url.render_as_string(hide_password=False),
        "AIS_DEV_MODE": "1",
    }
    env.pop("TEST_ADMIN_DATABASE_URL", None)
    # pytest's pythonpath setting only changes the current interpreter's sys.path.
    # The runtime check must also work in a venv where the SDK is not installed.
    sdk = Path(__file__).resolve().parents[2] / "sdk" / "python"
    env["PYTHONPATH"] = os.pathsep.join(
        [str(sdk)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    program = """
import json
from uuid import uuid4
from ais_client import AccountClient, Client, APIError
import httpx
from demos.loopback import local_server
from demos.recover_booking import run
demo = run()
with local_server() as base:
    assert httpx.get(base + "/v1/ready").status_code == 200
    with AccountClient(base) as account:
        signup = account.signup(uuid4().hex + "@example.test", "a long passphrase", "Runtime test")
        account.verify_email(signup["email_verification"]["token"])
        org = signup["organization"]["id"]
        key = account.create_api_key(org, name="reader", role="reader", modules=["coverage"])
        with Client(base, key["key"]) as reader:
            assert reader.capabilities()
            account.usage(org)
            account.revoke_api_key(org, key["id"])
            try:
                reader.capabilities()
            except APIError as error:
                assert error.status == 401
            else:
                raise AssertionError("Revoked key remained active")
        account.logout()
print(json.dumps(demo))
"""
    result = subprocess.run(
        [sys.executable, "-c", program],
        env=env,
        capture_output=True,
        text=True,
        timeout=40,
        check=True,
    )
    demo = json.loads(result.stdout)
    assert demo["final"] == "confirmed" and demo["credits_spent"] == 7
    assert demo["sync_state"] == "reviewed" and demo["journal_rebuild"]
