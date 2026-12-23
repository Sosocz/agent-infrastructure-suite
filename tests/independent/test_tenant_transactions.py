"""Cross-check T63 on disposable tenant data without relying on Compose's expected results."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

# Statements also seed positive controls. Every table must contain each tenant's own row.
ROWS = {
    "resources": "(org,kind,id,body) VALUES (:org,'probe',:tag,'{}')",
    "events": "(org,source,role,job,id,body) VALUES (:org,:kid,'agent','job',:tag,'{}')",
    "usage_log": "(org,source,operation) VALUES (:org,:kid,:tag)",
    "usage_counters": "(org,period,module) VALUES (:org,'2026-01',:tag)",
    "plan_changes": "(org,plan_from,plan_to,actor) VALUES (:org,'free','free',:tag)",
    "request_rate": "(org,subject,window_start,requests) VALUES (:org,:tag,0,1)",
    "console_log": "(org,actor,operation) VALUES (:org,:actor,:tag)",
    "sync_events": """(org,source,request_id,fingerprint,workspace,op,receipt)
                      VALUES (:org,:kid,:tag,'fp','ws','probe','{}')""",
}


def set_tenant(conn, org):
    conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": org})


def test_rls_across_commit_rollback_and_savepoint(db):
    from backend.core import issue

    tenants = []
    for _ in range(2):
        org = uuid4().hex
        kid, _ = issue(org, "agent", ["sync"])
        tenants.append({"org": org, "kid": kid, "actor": uuid4().hex, "tag": uuid4().hex})

    with db.connect() as conn:
        with conn.begin():
            pid = conn.scalar(text("SELECT pg_backend_pid()"))
            assert (
                conn.scalar(
                    text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user")
                )
                is False
            )
            protected = conn.scalars(
                text("""SELECT relname FROM pg_class WHERE relnamespace='public'::regnamespace
                        AND relrowsecurity AND relforcerowsecurity""")
            ).all()
            assert set(ROWS) <= set(protected)
            for record in tenants:
                set_tenant(conn, record["org"])
                conn.execute(
                    text("""INSERT INTO users(id,email,password_hash)
                            VALUES (:actor,:actor || '@test.invalid','disabled')"""),
                    record,
                )
                for table, fields in ROWS.items():
                    conn.execute(text(f"INSERT INTO {table} {fields}"), record)

        for own, other in (tenants, tenants[::-1]):
            for commit in (True, False):
                tx = conn.begin()
                assert conn.scalar(text("SELECT pg_backend_pid()")) == pid
                set_tenant(conn, own["org"])
                for table, fields in ROWS.items():
                    # Deliberately omit the application tenant predicate.
                    assert conn.scalars(text(f"SELECT org FROM {table}")).all() == [own["org"]]
                    with pytest.raises(DBAPIError) as denied, conn.begin_nested():
                        conn.execute(
                            text(f"INSERT INTO {table} {fields}"), other | {"tag": uuid4().hex}
                        )
                    assert denied.value.orig.sqlstate == "42501", table
                savepoint = conn.begin_nested()
                set_tenant(conn, other["org"])
                assert conn.scalars(text("SELECT org FROM resources")).all() == [other["org"]]
                savepoint.rollback()
                assert conn.scalars(text("SELECT org FROM resources")).all() == [own["org"]]
                if commit:
                    tx.commit()
                else:
                    tx.rollback()
                with conn.begin():
                    for table in ROWS:
                        assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


def create_sample(api, org, product, marker):
    from backend.core import issue

    def post(path, body):
        return api("POST", path, body, tenant=org, modules=(product,))

    if product == "sync":
        member = issue(org, "agent", ["sync"])[0]
        record = post("sync", {"op": "create_workspace", "members": [member], "request_id": "same"})
        return f"sync/{record['workspace']}/members", member
    if product == "transfers":
        record = post("transfers/export", {"goal": marker, "dependencies": {"node": []}})
        return f"transfers/{record['id']}", marker
    if product in ("audit", "verify"):
        observer = issue(org, "observer", [product])[0]
        manifest = {"revision": marker, "criterion_sha256": "a" * 64, "artifacts": {"x": "b" * 64}}
        policy = (
            manifest
            if product == "verify"
            else {
                "consent": True,
                "minimum_coverage": "0.5",
                "risk_limit": "0.05",
                "campaign": manifest | {"family": "slice", "budget": "0.05"},
            }
        )
        record = post(f"{product}/prepare", policy | {"request_id": "same", "observer": observer})
        return f"{product}/{record['id']}/status", marker
    if product == "topology":
        case = {
            "request_id": "same",
            "graph": {"a": [], "b": ["a"]},
            "sources": ["a"],
            "effects": ["b"],
            "risks": {"a": int(marker)},
        }
        record = post("topology/fixed-risk", case)
        return f"topology/{record['id']}", int(marker)
    record = post(
        "independence/analyze",
        {
            "request_id": "same",
            "graph": {marker: ["s"]},
            "origins": {"s": "source"},
            "evidence": [marker],
        },
    )
    return f"independence/{record['id']}", [marker]


@pytest.mark.parametrize(
    "product", ["sync", "transfers", "verify", "audit", "topology", "independence"]
)
def test_profile_reads_verify_contents_and_grants(api, product, monkeypatch):
    if product == "topology":
        pytest.importorskip("ortools")
    # Exercise the separate admission transaction before the application read.
    monkeypatch.setenv("AIS_RATE_ORG_PER_SECOND", "100")
    tenants = [api.org, uuid4().hex]
    records = [create_sample(api, org, product, str(731 + i)) for i, org in enumerate(tenants)]
    assert records[0][0] != records[1][0]
    for i, (path, expected) in enumerate(records):
        body = api("GET", path, tenant=tenants[i], modules=(product,))
        if product == "sync":
            assert expected in {m["member"] for m in body["members"] if m["active"]}
        elif product == "transfers":
            assert body["manifest"]["goal"] == expected
        elif product in ("verify", "audit"):
            assert body["scope"]["revision"] == expected
        elif product == "topology":
            assert body["result"]["worst_open_path_ppm"] == expected
        else:
            assert body["result"]["selected"] == expected
        api("GET", path, tenant=tenants[1 - i], modules=(product,), code=404)
        api("GET", path, tenant=tenants[i], modules=("coverage",), code=403)
        api("GET", path, role=None, code=401)
