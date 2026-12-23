from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.api.test_sync_team import team  # noqa:F401


def test_projection_matches_live_reservations_in_request_order(team, db):  # noqa:F811
    from backend.main import app

    ws = team.ws
    team("a", "reserve", workspace=ws, resources=["nested/data", "other"])
    team("b", "reserve", workspace=ws, resources=["third"])
    team("b", "release", workspace=ws, resources=["third"], epochs={"third": 1})

    path = "/v1/sync/" + ws + "/reservation-flow"
    names = ["other", "absent", "nested/data", "third", "other"]
    with TestClient(app) as client:
        caller = {"X-API-Key": team.keys["c"][1]}
        received = client.post(path, headers=caller, json={"resources": names})
        assert received.status_code == 200, received.text
        view = received.json()
        assert not view["can_execute"] and view["cache_ttl_seconds"] == 0
        rows = team("c", f"/{ws}/reservations")["reservations"]
        expected = {
            r["resource"]: {
                "resource": r["resource"],
                "holder": r["owner"],
                "epoch": r["epoch"],
                "lease_expires_at": r["expires_at"],
            }
            for r in rows
        }
        assert view["flows"] == [expected[n] for n in ("other", "nested/data")]
        with db.begin() as conn:
            conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": team.org})
            conn.execute(
                text("""UPDATE resources SET body=jsonb_set(body,'{expires_at}',
                           to_jsonb(clock_timestamp()-interval '1 second'))
                        WHERE org=:org AND kind='sync_reservation' AND body->>'resource'='other'"""),
                {"org": team.org},
            )
        assert client.post(path, headers=caller, json={"resources": names}).json()["flows"] == [
            expected["nested/data"]
        ]
        assert client.post(path, headers=caller, json={"resources": ["../bad"]}).status_code == 422
        assert (
            client.post(
                path,
                headers={"X-API-Key": team.keys["outsider"][1]},
                json={"resources": names},
            ).status_code
            == 404
        )
