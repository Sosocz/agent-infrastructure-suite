"""Local provisioning with database access. The API never provisions its own observers."""

import argparse
import json

from sqlalchemy import text

from backend import SCHEMA_REVISION
from backend.serve import configure


def grant_runtime(conn, role):
    """Grant an existing dedicated login the application privileges for SCHEMA_REVISION."""
    valid = conn.execute(
        text("""
        SELECT rolcanlogin AND NOT (rolsuper OR rolcreaterole OR rolcreatedb
            OR rolreplication OR rolbypassrls)
            AND NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE member=r.oid)
            AND NOT has_schema_privilege(r.oid, 'public', 'CREATE')
            AND NOT has_database_privilege(r.oid, current_database(), 'CREATE')
            AND has_schema_privilege(r.oid, 'public', 'USAGE')
            AND has_database_privilege(r.oid, current_database(), 'CONNECT')
        FROM pg_roles r WHERE rolname=:role
        """),
        {"role": role},
    ).scalar_one_or_none()
    if not valid:
        raise ValueError("dedicated_unprivileged_runtime_login_required")
    if (
        conn.exec_driver_sql("SELECT version_num FROM public.alembic_version").scalar_one()
        != SCHEMA_REVISION
    ):
        raise ValueError("runtime_grants_schema_mismatch")
    immutable = (
        "events",
        "usage_log",
        "console_log",
        "sync_events",
        "plan_changes",
        "billing_credit_entries",
        "issuer_keys",
        "alembic_version",
        "signal_events",
        "web_revisions",
        "web_notices",
        "fed_entries",
        "fed_forks",
    )
    if conn.execute(
        text("""
        SELECT EXISTS (
            SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            JOIN pg_roles r ON r.rolname=:role
            WHERE n.nspname='public' AND c.relkind IN ('r','S')
            AND (c.relowner=r.oid OR (c.relkind='r' AND (
                has_table_privilege(r.oid,c.oid,'TRUNCATE,TRIGGER')
                OR (c.relname=ANY(:immutable) AND
                    (has_table_privilege(r.oid,c.oid,'UPDATE,DELETE')
                    OR has_any_column_privilege(r.oid,c.oid,'UPDATE')))
                OR (c.relname IN ('issuer_keys','alembic_version') AND
                    has_any_column_privilege(r.oid,c.oid,'INSERT'))
            ))))
        """),
        {"role": role, "immutable": list(immutable)},
    ).scalar_one():
        raise ValueError("runtime_login_has_excess_privileges")

    grantee = conn.dialect.identifier_preparer.quote(role)
    append = "public.events, public.usage_log, public.console_log, public.sync_events, public.plan_changes, public.billing_credit_entries, public.signal_events, public.web_revisions, public.web_notices, public.fed_entries, public.fed_forks"
    conn.exec_driver_sql(f"GRANT SELECT, INSERT ON {append} TO {grantee}")
    conn.exec_driver_sql(f"GRANT SELECT ON public.issuer_keys, public.alembic_version TO {grantee}")
    writable = {
        "organizations": "plan",
        "api_keys": "revoked, revoked_at",
        "resources": "body, version",
        "users": "password_hash, email_verified_at",
        "memberships": "role",
        "sessions": "revoked",
        "account_tokens": "used_at",
        "usage_counters": "count",
        "billing_wallets": "balance, granted, consumed",
        "billing_checkouts": "state",
        "request_rate": "window_start, requests",
        "public_rate": "window_start, requests",
        "signal_latest": "seq",
        "signal_cursors": "cursor",
        "web_feeds": "cursor, publisher",
        "web_facts": "seq, version, state, next_us",
        "web_claims": "status, statements, rank, weight, cost, changed_seq",
        "web_branches": "revision, body, status, author",
        "web_cursors": "cursor",
        "fed_issuers": "policy, state, head_seq, head_hash, head_at_us, active_key",
    }
    for table, columns in writable.items():
        conn.exec_driver_sql(
            f"GRANT SELECT, INSERT, UPDATE ({columns}) ON public.{table} TO {grantee}"
        )
    conn.exec_driver_sql(f"GRANT SELECT, INSERT, DELETE ON public.login_failures TO {grantee}")
    conn.exec_driver_sql(f"GRANT DELETE ON public.memberships, public.web_edges TO {grantee}")
    conn.exec_driver_sql(f"GRANT SELECT, INSERT ON public.web_edges TO {grantee}")
    conn.exec_driver_sql(f"GRANT SELECT ON public.signal_event_records TO {grantee}")
    conn.exec_driver_sql(
        f"GRANT USAGE ON SEQUENCE public.suite_event_order, public.sync_events_seq_seq TO {grantee}"
    )
    conn.exec_driver_sql(
        f"GRANT SELECT, INSERT, UPDATE (trial, min_contributors, consented_at, revoked_at) "
        f"ON public.pulse_pool_consents TO {grantee}"
    )
    conn.exec_driver_sql(
        f"GRANT SELECT, INSERT, DELETE ON public.pulse_pool_partners, public.pulse_pool_cells "
        f"TO {grantee}"
    )
    return {"role": role, "schema": SCHEMA_REVISION, "runtime_grants": "applied"}


def run(argv=None):
    configure()
    from backend.core import issue, revoke, roles

    cli = argparse.ArgumentParser()
    commands = cli.add_subparsers(dest="action", required=True)
    add = commands.add_parser("issue")
    add.add_argument("org")
    add.add_argument("role", choices=roles)
    add.add_argument("modules", nargs="+")
    remove = commands.add_parser("revoke")
    remove.add_argument("id")
    plan = commands.add_parser("set-plan", help="activate a plan after an offline agreement")
    plan.add_argument("org")
    plan.add_argument("plan")
    verify = commands.add_parser("verify-email", help="mark an address verified (no mailer yet)")
    verify.add_argument("email")
    code = commands.add_parser("invitation-code", help="deliver an invitation without a mailer")
    code.add_argument("email")
    code.add_argument("org")
    reset = commands.add_parser("reset-password", help="temporary password, closes every session")
    reset.add_argument("email")
    issuer = commands.add_parser("signing-key", help="Manage the platform certificate issuer")
    operations = issuer.add_subparsers(dest="operation", required=True)
    operations.add_parser("init")
    operations.add_parser("rotate")
    operations.add_parser("revoke").add_argument("kid")
    commands.add_parser("trust-export").add_argument("org")
    commands.add_parser(
        "grant-runtime", help="Grant a dedicated PostgreSQL runtime login"
    ).add_argument("role")
    migrate = commands.add_parser(
        "migrate", help="upgrade the tables, then grant the API its rights"
    )
    migrate.add_argument("--runtime", help="dedicated PostgreSQL login of the API")
    args = cli.parse_args(argv)
    if args.action == "migrate":
        from alembic import command
        from alembic.config import Config

        from backend.core import engine

        command.upgrade(Config("alembic.ini"), "head")
        if not args.runtime:
            return {"schema": SCHEMA_REVISION}
        with engine.begin() as conn:
            return grant_runtime(conn, args.runtime)
    if args.action == "grant-runtime":
        from backend.core import engine

        with engine.begin() as conn:
            return grant_runtime(conn, args.role)
    if args.action in {"trust-export", "signing-key"}:
        from backend import issuers
        from backend.core import engine

        with engine.begin() as conn:
            if args.action == "trust-export":
                return issuers.registry(conn, args.org).model_dump()
            return issuers.manage(conn, args.operation, getattr(args, "kid", None))
    if args.action == "revoke":
        return {"revoked": revoke(args.id)}
    if args.action in {"set-plan", "verify-email", "invitation-code", "reset-password"}:
        from backend import accounts

        if args.action == "invitation-code":
            return accounts.invitation_code_by_operator(args.email, args.org)
        if args.action == "reset-password":
            return accounts.reset_password_by_operator(args.email)

        if args.action == "set-plan":
            return accounts.set_plan(args.org, args.plan)
        return accounts.verify_email_by_operator(args.email)
    kid, key = issue(args.org, args.role, args.modules)
    return {"id": kid, "key": key}


if __name__ == "__main__":
    print(json.dumps(run()))
