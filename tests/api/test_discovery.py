from sqlalchemy import text

from tests.api.test_sync_team import team  # noqa:F401


def test_resolution_rechecks_current_authority(team, db, api):  # noqa:F811
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": team.org})
        conn.execute(
            text(
                "UPDATE resources SET body=jsonb_set(body,'{agent_names}',jsonb_build_object('worker',cast(:target AS text))) WHERE org=:org AND kind='sync_workspace' AND id=:ws"
            ),
            {"target": team.id["b"], "org": team.org, "ws": team.ws},
        )
    path = f"/{team.ws}/resolve/worker"
    result = team("a", path)
    assert result["member"] == team.id["b"]
    assert result["cache_ttl_seconds"] == 0
    team("outsider", path, code=404)
    api("GET", "sync" + path, modules=("sync",), code=404)
    team("a", f"/{team.ws}/resolve/missing", code=404)
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": team.org})
        conn.execute(
            text("UPDATE api_keys SET revoked=true WHERE org=:org AND id=:id"),
            {"org": team.org, "id": team.id["b"]},
        )
    team("a", path, code=404)


def test_names_are_registered_with_the_workspace(team):  # noqa:F811
    names = {"worker": team.id["b"]}
    spec = {"rid": "named", "members": [team.id["b"]], "agent_names": names}
    made = team("m", "create_workspace", **spec)
    assert team("m", "create_workspace", **spec) == made and made["agent_names"] == names
    assert team("b", f"/{made['workspace']}/resolve/worker")["member"] == team.id["b"]
    stranger = {"worker": team.id["c"]}
    team("m", "create_workspace", members=[team.id["b"]], agent_names=stranger, code=422)
    assert "agent_names" not in team("m", "create_workspace", members=[])
