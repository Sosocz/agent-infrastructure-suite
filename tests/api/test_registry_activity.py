from ais_client import mcp
from sqlalchemy import text

from tests.api.test_sync_team import team  # noqa:F401
from tests.api.test_t83_registry import clients, offer


def test_registry_observes_activity_separately_from_declared_status(team, db):  # noqa: F811
    sdk = clients(team)
    ws = team.ws
    team("a", "reserve", workspace=ws, resources=["worker/a"])
    sdk["a"].register_capability(ws, offer("worker/a"))

    def read():
        result = mcp.call_tool(
            sdk["b"], "ais_sync_resolve_capability", {"workspace": ws, "capability": "summarize"}
        )["structuredContent"]
        assert not result["can_execute"] and result["cache_ttl_seconds"] == 0
        return result["providers"]

    before = read()[0]
    assert before["last_sync_activity"] and before["stated_status"] is None
    team("a", "presence", workspace=ws, status="offline", note="private reason")
    after = read()[0]
    assert after["last_sync_activity"] >= before["last_sync_activity"]
    assert after["stated_status"] == "offline" and after["status_stated_at"]
    assert "private reason" not in str(after)
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": team.org})
        conn.execute(
            text("""UPDATE resources SET body=jsonb_set(body,'{expires_at}',
            to_jsonb((statement_timestamp() - interval '1 second')::text))
            WHERE org=:org AND kind='sync_reservation' AND body->>'resource'='worker/a'"""),
            {"org": team.org},
        )
    assert read() == []
