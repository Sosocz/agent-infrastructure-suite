"""F-V6-01 regression. Two HTTP clients with the same key and disposable PostgreSQL state."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.api.test_sync_team import team  # noqa: F401


def expire(db, team, name):  # noqa: F811
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :o,true)"), {"o": team.org})
        changed = conn.execute(
            text("""
            UPDATE resources SET body=jsonb_set(body,'{expires_at}',
            to_jsonb(clock_timestamp()-interval '1 second'))
            WHERE org=:o AND kind='sync_reservation' AND body->>'resource'=:name
            """),
            {"o": team.org, "name": name},
        )
        assert changed.rowcount == 1


@pytest.mark.parametrize("legacy", [True, False])
def test_first_delivery_after_same_identity_reacquisition(db, team, legacy):  # noqa: F811
    from backend.main import app

    ws = team.ws
    held = team("a", "reserve", workspace=ws, resources=["a", "z"])["held"]
    token = {row["resource"]: row["epoch"] for row in held}
    pending = {"workspace": ws, "request_id": "late", "resources": ["a", "z"], "op": "release"}
    if not legacy:
        pending["epochs"] = token
    expire(db, team, "z")
    renewed = team("a", "reserve", workspace=ws, resources=["z"])["held"]
    assert renewed == [{"resource": "z", "epoch": 2}]
    with TestClient(app, headers={"X-API-Key": team.keys["a"][1]}) as other:
        response = other.post("/v1/sync", json=pending)
    live = {
        row["resource"]: row["epoch"] for row in team("b", f"/{ws}/reservations")["reservations"]
    }
    assert (response.status_code, live) == (409, {"a": 1, "z": 2})
    team("b", "reserve", workspace=ws, resources=["a"], code=409)
    team("a", "release", workspace=ws, resources=["z", "a"], epochs={"a": 1, "z": 2})


def test_lost_release_response_and_renewal(team):  # noqa: F811
    ws = team.ws
    lease = {"workspace": ws, "resources": ["file.py"]}
    original = team("a", "reserve", **lease)
    extended = team("a", "reserve", rid="renew", epochs={"file.py": 1}, **lease)
    assert original["held"][0]["epoch"] == 1
    assert extended["held"][0]["epoch"] == 2
    assert team("a", "reserve", rid="renew", epochs={"file.py": 1}, **lease) == extended
    team("a", "release", epochs={"file.py": 1}, code=409, **lease)
    epochs = {"file.py": 2}
    released = team("a", "release", rid="one", epochs=epochs, **lease)
    assert team("a", "reserve", **lease)["held"][0]["epoch"] == 3
    assert team("a", "release", rid="one", epochs=epochs, **lease) == released
    team("a", "release", rid="one", epochs={"file.py": 3}, code=409, **lease)
    team("b", "reserve", **lease, code=409)
    team("a", "release", epochs={"file.py": 3}, **lease)
