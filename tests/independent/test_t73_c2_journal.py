"""T73-C2. Independent SQL trigger boundary. No destructive DDL or table truncate."""

import pytest
from sqlalchemy.exc import DBAPIError

from tests.api.test_c3_economic_reservations import bank  # noqa: F401


@pytest.mark.parametrize("attack", ["body", "identity", "kind", "delete", "upsert", "merge"])
def test_economic_entry_cannot_be_mutated_through_sql(bank, attack):  # noqa: F811
    econ, call, transaction, quote, _, actor, _, _ = bank
    call(econ.reserve_credits, "budget", *quote("one"), who=actor)
    with transaction() as ctx:
        row = ctx.list("economic_entry").first()
        key = row["id"]
        original = row["body"]
    args = {"id": key}
    statements = {
        "body": "UPDATE resources SET body='{}'::jsonb WHERE org=:org AND kind='economic_entry' AND id=:id",
        "identity": "UPDATE resources SET id=id || '-other' WHERE org=:org AND kind='economic_entry' AND id=:id",
        "kind": "UPDATE resources SET kind='other' WHERE org=:org AND kind='economic_entry' AND id=:id",
        "delete": "DELETE FROM resources WHERE org=:org AND kind='economic_entry' AND id=:id",
        "upsert": """INSERT INTO resources(org,kind,id,body) VALUES (:org,'economic_entry',:id,'{}'::jsonb)
                    ON CONFLICT(org,kind,id) DO UPDATE SET body=excluded.body""",
        "merge": """MERGE INTO resources r USING (SELECT :id AS id, :org AS org) s
                   ON r.org=s.org AND r.kind='economic_entry' AND r.id=s.id
                   WHEN MATCHED THEN UPDATE SET body='{}'::jsonb""",
    }
    with pytest.raises(DBAPIError) as exc, transaction() as ctx:
        ctx.sql(statements[attack], **args)
    assert exc.value.orig.sqlstate == "42501"
    assert "economic_journal_immutable" in str(exc.value.orig)
    with transaction() as ctx:
        assert ctx.get("economic_entry", key)["body"] == original
    assert call(econ.rebuild_reservations, "budget")["projection_matches"] is True


def test_new_entry_kind_cannot_be_created_by_update_but_other_rows_still_work(bank):  # noqa: F811
    _, _, transaction, _, _, _, _, _ = bank
    with transaction() as ctx:
        row = ctx.create("c2_fixture", {"value": 1}, id="allowed")
        ctx.sql(
            "UPDATE resources SET body=cast(:payload AS jsonb) WHERE org=:org AND kind='c2_fixture'",
            payload='{"value":2}',
        )
        assert ctx.get("c2_fixture", row["id"])["body"] == {"value": 2}
    with pytest.raises(DBAPIError) as exc, transaction() as ctx:
        ctx.sql("UPDATE resources SET kind='economic_entry' WHERE org=:org AND kind='c2_fixture'")
    assert exc.value.orig.sqlstate == "42501"
    with transaction() as ctx:
        assert ctx.get("c2_fixture", "allowed")["body"] == {"value": 2}
