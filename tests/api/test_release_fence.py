from sqlalchemy import text

from tests.api.test_sync_team import team  # noqa: F401


def test_same_identity_delayed_release_atomic_and_replay(team, db):  # noqa: F811
    args = {"workspace": team.ws, "resources": ["a", "z"]}
    first = team("a", "reserve", rid="first", **args)
    assert team("a", "reserve", rid="first", **args)["held"] == first["held"]
    old = {"a": 1, "z": 1}
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": team.org})
        conn.execute(
            text("""UPDATE resources SET body=jsonb_set(body,'{expires_at}',
            to_jsonb(clock_timestamp()-interval '1 second'))
            WHERE org=:org AND kind='sync_reservation' AND body->>'resource'='z'"""),
            {"org": team.org},
        )
    team("a", "release", **args, epochs=old, code=409)
    current = {"a": 2, "z": 2}
    team("a", "reserve", **args, epochs=old, code=409)
    team("a", "reserve", **args, epochs={"a": 1})
    team("a", "reserve", **args, epochs=old, code=409)
    team("a", "release", **args, code=409)
    team("a", "release", **args, epochs=old, code=409)
    team("a", "release", **args, epochs={"a": 2, "z": 1}, code=409)
    team("a", "release", **args, epochs={"a": 1}, code=409)
    team("b", "release", **args, epochs=current, code=409)
    team("a", "release", **args, epochs={"a": True, "z": 2}, code=422)
    live = team("a", f"/{team.ws}/reservations")["reservations"]
    assert {r["resource"]: r["epoch"] for r in live} == current
    receipt = team("a", "release", **args, epochs=current, rid="retry")
    team("a", "reserve", **args)
    assert team("a", "release", **args, epochs=current, rid="retry") == receipt
    team("a", "release", **args, epochs={"a": 2, "z": 3}, rid="retry", code=409)
    assert len(team("a", f"/{team.ws}/reservations")["reservations"]) == 2


def _renew(key, workspace, gate):
    from uuid import uuid4

    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app) as client:
        gate.wait(timeout=25)
        response = client.post(
            "/v1/sync",
            headers={"X-API-Key": key},
            json={
                "op": "reserve",
                "workspace": workspace,
                "resources": ["same"],
                "request_id": uuid4().hex,
                "epochs": {"same": 1},
            },
        )
        return response.status_code


def test_process_renewal_fence(team):  # noqa: F811
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context

    team("a", "reserve", workspace=team.ws, resources=["same"])
    ctx = get_context("spawn")
    with ctx.Manager() as manager, ProcessPoolExecutor(2, mp_context=ctx) as pool:
        gate = manager.Barrier(2)
        jobs = [pool.submit(_renew, team.keys["a"][1], team.ws, gate) for _ in range(2)]
        assert sorted(job.result(timeout=45) for job in jobs) == [200, 409]
    team("a", "release", workspace=team.ws, resources=["same"], epochs={"same": 2})
