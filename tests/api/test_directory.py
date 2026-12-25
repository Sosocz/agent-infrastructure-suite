"""Agent names can change, and names and capabilities are found across the caller's own workspaces only."""

from fastapi.testclient import TestClient

from tests.api.test_sync_team import team  # noqa:F401


def names(team, ws):  # noqa:F811
    return team("m", f"/{ws}/members")


def test_names_change_against_the_revision_read(team):  # noqa:F811
    ws = team("m", "create_workspace", members=[team.id["a"], team.id["b"]])["workspace"]
    revision = names(team, ws)["directory_revision"]
    spec = {
        "workspace": ws,
        "directory_revision": revision,
        "agent_names": {"builder": team.id["a"]},
        "rid": "rename",
    }
    team("a", "set_agent_names", **(spec | {"rid": "x"}), code=403)
    done = team("m", "set_agent_names", **spec)
    assert done["directory_revision"] == revision + 1 == names(team, ws)["directory_revision"]
    assert team("m", "set_agent_names", **spec) == done  # a retry returns the receipt
    team("m", "set_agent_names", **(spec | {"rid": "late"}), code=409)
    assert team("b", f"/{ws}/resolve/builder")["member"] == team.id["a"]
    moved = spec | {"rid": "2", "directory_revision": revision + 1}
    team("m", "set_agent_names", **(moved | {"agent_names": {"x": team.id["c"]}}), code=422)
    team("m", "set_agent_names", **(moved | {"rid": "3", "agent_names": {"tester": team.id["b"]}}))
    team("b", f"/{ws}/resolve/builder", code=404)
    assert team("a", f"/{ws}/resolve/tester")["member"] == team.id["b"]


def test_search_covers_the_callers_workspaces_only(team):  # noqa:F811
    make = lambda *who: team(
        "m",
        "create_workspace",
        members=[team.id[w] for w in who],
        agent_names={"builder": team.id[who[0]]},
    )["workspace"]
    one, two, hidden = make("a", "b"), make("b", "a"), make("b")
    found = team("a", "/directory/agents/builder")
    assert {(x["workspace"], x["member"]) for x in found["agents"]} == {
        (one, team.id["a"]),
        (two, team.id["b"]),
    }
    assert not found["truncated"] and hidden not in str(found)
    assert team("outsider", "/directory/agents/builder")["agents"] == []

    def offer(ws, who, cost):
        held = team(who, "reserve", workspace=ws, resources=["gpu"])["held"][0]
        spec = {
            "resource": "gpu",
            "epoch": held["epoch"],
            "capability": "render",
            "version": "1",
            "protocol": "mcp",
            "unit_cost_micros": cost,
            "max_units": 5,
        }
        from backend.main import app

        with TestClient(app) as client:
            path, headers = f"/v1/sync/{ws}/capabilities", {"X-API-Key": team.keys[who][1]}
            assert client.post(path, json=spec, headers=headers).status_code == 200

    offer(one, "a", 30), offer(two, "b", 10), offer(hidden, "b", 1)
    ranked = team("a", "/directory/capabilities/render")
    assert [(p["workspace"], p["unit_cost_micros"]) for p in ranked["providers"]] == [
        (two, 10),
        (one, 30),
    ]
    assert all(p["last_sync_activity"] for p in ranked["providers"])
    cheap = team("a", "/directory/capabilities/render?max_unit_cost_micros=20")
    assert [p["workspace"] for p in cheap["providers"]] == [two]
    local = team("a", f"/{one}/capabilities/render")
    assert [p["workspace"] for p in local["providers"]] == [one] and local["workspace"] == one
    assert team("outsider", "/directory/capabilities/render")["providers"] == []
