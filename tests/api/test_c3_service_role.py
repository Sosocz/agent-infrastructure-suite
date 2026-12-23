"""Fresh PostgreSQL LOGIN with no membership in the migrator role."""

import os
import secrets
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from tests.api.test_c3_economic_reservations import bank  # noqa:F401


@pytest.fixture
def service(db):
    value = os.environ.get("TEST_ADMIN_DATABASE_URL")
    if not value:
        pytest.fail(
            "Set TEST_ADMIN_DATABASE_URL to an administrator of the same isolated _test database"
        )
    target = make_url(value)
    assert target.database == db.url.database and target.database.endswith("_test")
    assert (
        target.host in ("127.0.0.1", "localhost")
        and target.host == db.url.host
        and target.port == db.url.port
    )
    name = "c3_service_" + uuid4().hex[:16]
    password = secrets.token_urlsafe(32)
    url = target.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS"
            ).format(sql.Identifier(name), sql.Literal(password))
        )
        admin.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(target.database), sql.Identifier(name)
            )
        )
        admin.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(name)))
        admin.execute(
            sql.SQL("GRANT SELECT,INSERT,UPDATE,DELETE ON public.resources TO {}").format(
                sql.Identifier(name)
            )
        )
        admin.execute(sql.SQL("GRANT SELECT ON public.api_keys TO {}").format(sql.Identifier(name)))
        # Row-locking a key requires an UPDATE column privilege.
        # This synthetic login can change only its display-name column.
        admin.execute(
            sql.SQL("GRANT UPDATE(name) ON public.api_keys TO {}").format(sql.Identifier(name))
        )
    engine = create_engine(db.url.set(username=name, password=password), hide_parameters=True)
    try:
        yield engine
    finally:
        engine.dispose()
        # The synthetic test identity is retained without connection credentials.
        # No existing role, key or data is deleted.


def test_nonowner_login_cannot_mutate_or_reclassify_journal(bank, service):  # noqa:F811
    from backend.core import Context

    e, _, _, signed, _, actor, _, org = bank
    with service.begin() as conn:
        identity, session, superuser, bypass, owner = conn.exec_driver_sql(
            """SELECT current_user,session_user,rolsuper,rolbypassrls,
            (SELECT pg_get_userbyid(relowner) FROM pg_class WHERE oid='resources'::regclass)
            FROM pg_roles WHERE rolname=current_user"""
        ).first()
        assert identity == session and identity != owner and not superuser and not bypass
        c = Context(conn, org, actor, "agent", ["economics"])
        c.sql("SELECT set_config('suite.org',:org,true)")
        e.reserve_credits(c, "budget", *signed("service-op"))
        e.mark_possible_effect(c, "budget", "service-op")
    statements = [
        "UPDATE resources SET body=body||jsonb_build_object('changed',true) WHERE org=:org AND kind='economic_entry'",
        "DELETE FROM resources WHERE org=:org AND kind='economic_entry'",
        "UPDATE resources SET kind='other' WHERE org=:org AND kind='economic_entry'",
        "UPDATE resources SET kind='economic_entry' WHERE org=:org AND kind='economic_pool'",
        "ALTER TABLE resources DISABLE TRIGGER ALL",
        "TRUNCATE resources",
        "SET ROLE " + owner,
    ]
    from sqlalchemy.exc import DBAPIError

    for statement in statements:
        with pytest.raises(DBAPIError) as error, service.begin() as conn:
            c = Context(conn, org, actor, "agent", ["economics"])
            c.sql("SELECT set_config('suite.org',:org,true)")
            c.sql(statement)
        assert error.value.orig.sqlstate == "42501"
    with service.begin() as conn:
        c = Context(conn, uuid4().hex, actor, "agent", ["economics"])
        c.sql("SELECT set_config('suite.org',:org,true)")
        assert not c.sql("SELECT 1 FROM resources").first()
