from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from ais_client import APIError, Client

from tests.api.test_sdk_products import URL, transport  # noqa:F401
from tests.api.test_sync_team import team  # noqa:F401


def test_lifecycle_uses_real_lease_and_remains_read_only(team, transport):  # noqa:F811
    workspace = team.ws
    receipt = team("a", "reserve", workspace=workspace, resources=["vm"], lease_seconds=60)
    epoch = receipt["held"][0]["epoch"]
    observation = {
        "resource": "vm",
        "owner": team.id["a"],
        "epoch": epoch,
        "observed_at": datetime.now(UTC).isoformat(),
        "exists": True,
    }
    spec = {"workspace": workspace, "observations": [observation], "max_age_seconds": 30}
    before = team("a", f"/{workspace}/reservations")
    with Client(URL, team.keys["a"][1], transport=transport) as client:
        retained = client.inspect_resource_lifecycle(spec)
        assert retained["resources"] == {"vm": "retained"}
        assert retained["can_delete"] is False
        for update in (
            {"epoch": epoch + 1},
            {"owner": team.id["b"]},
            {"observed_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat()},
        ):
            result = client.inspect_resource_lifecycle(
                spec | {"observations": [observation | update]}
            )
            assert result["resources"]["vm"] == "unknown"
    assert team("a", f"/{workspace}/reservations") == before
    team("a", "release", workspace=workspace, resources=["vm"], epochs={"vm": epoch})
    with Client(URL, team.keys["a"][1], transport=transport) as client:
        assert client.inspect_resource_lifecycle(spec)["resources"]["vm"] == "orphan_candidate"


def test_lifecycle_rejects_nonmember_and_other_tenant(team, transport):  # noqa:F811
    from backend.core import issue

    _, foreign = issue(uuid4().hex, "agent", ["sync"])
    spec = {
        "workspace": team.ws,
        "max_age_seconds": 30,
        "observations": [
            {
                "resource": "vm",
                "owner": team.id["a"],
                "epoch": 1,
                "observed_at": datetime.now(UTC).isoformat(),
                "exists": True,
            }
        ],
    }
    for key in (team.keys["outsider"][1], foreign):
        with Client(URL, key, transport=transport) as client:
            with pytest.raises(APIError) as error:
                client.inspect_resource_lifecycle(spec)
            assert error.value.status == 404


def test_authenticated_inventory_mcp(team, transport):  # noqa:F811
    from ais_client.mcp import TOOLS

    observation = {
        "resource": "vm",
        "owner": team.id["a"],
        "epoch": team("a", "reserve", workspace=team.ws, resources=["vm"], lease_seconds=60)[
            "held"
        ][0]["epoch"],
        "observed_at": datetime.now(UTC).isoformat(),
        "exists": True,
    }
    submission = {"workspace": team.ws, "observations": [observation]}
    publish = TOOLS["ais_sync_submit_resource_inventory"][2]
    inspect = TOOLS["ais_sync_inspect_resource_inventory"][2]
    with Client(URL, team.keys["m"][1], transport=transport) as manager:
        inventory = publish(manager, submission)["id"]
    request = {"workspace": team.ws, "inventory": inventory, "max_age_seconds": 30}
    with Client(URL, team.keys["a"][1], transport=transport) as client:
        with pytest.raises(APIError) as error:
            publish(client, submission)
        assert error.value.status == 403
        result = inspect(client, request)
        assert result["publisher"] == team.id["m"]
        assert result["resources"] == {"vm": "retained"}
        assert result["can_delete"] is False
        foreign_workspace = team("m", "create_workspace", members=[team.id["a"]])["workspace"]
        with pytest.raises(APIError) as error:
            inspect(client, request | {"workspace": foreign_workspace})
        assert error.value.status == 404
        team(
            "a", "release", workspace=team.ws, resources=["vm"], epochs={"vm": observation["epoch"]}
        )
        assert inspect(client, request)["resources"] == {"vm": "orphan_candidate"}
