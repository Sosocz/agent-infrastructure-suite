from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256

import pytest
from ais_client import APIError, Client
from sqlalchemy import text

from tests.api.test_sdk_products import URL, transport  # noqa:F401
from tests.api.test_sync_team import team  # noqa:F401


def specification(crew):
    return {
        "request_id": "temperature",
        "workspace": crew.ws,
        "measurement": "room-temperature",
        "unit": "celsius",
        "max_age_seconds": 30,
        "deadline": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
    }


def test_observation_request_uses_existing_task_journal(team, transport):  # noqa:F811
    spec = specification(team)
    with Client(URL, team.keys["m"][1], transport=transport) as manager:
        receipt = manager._call("POST", "sync/observations", spec)
        assert manager._call("POST", "sync/observations", spec) == receipt
        read = manager._call("GET", "sync/observations/" + receipt["id"])
        assert read["task_state"] == "ready" and read["contract_current"] is True
        assert read["observation_verified"] is False
        task = team("a", "claim_task", workspace=team.ws, task=receipt["task"], revision=1)
        value_digest = sha256(b"21 celsius").hexdigest()
        team(
            "a",
            "submit_result",
            workspace=team.ws,
            task=receipt["task"],
            revision=1,
            epoch=task["epoch"],
            result_sha256=value_digest,
        )
        read = manager._call("GET", "sync/observations/" + receipt["id"])
        assert read["result_sha256"] == value_digest and read["task_state"] == "submitted"
        assert read["observation_verified"] is False and read["can_execute"] is False
        with pytest.raises(APIError) as error:
            manager._call("POST", "sync/observations", spec | {"unit": "fahrenheit"})
        assert error.value.code == "request_id_conflict"


def test_observation_request_concurrent_retries_are_atomic(team, transport, db):  # noqa:F811
    spec = specification(team)
    with (
        Client(URL, team.keys["m"][1], transport=transport) as manager,
        ThreadPoolExecutor(4) as pool,
    ):
        receipts = list(
            pool.map(lambda _: manager._call("POST", "sync/observations", spec), range(4))
        )
    assert receipts == [receipts[0]] * 4
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": team.org})
        counts = conn.execute(
            text(
                "SELECT kind,count(*) FROM resources WHERE org=:org "
                "AND kind IN ('sync_task','observation_request_v1') GROUP BY kind"
            ),
            {"org": team.org},
        ).all()
    assert dict(counts) == {"sync_task": 1, "observation_request_v1": 1}


def test_observation_request_enforces_membership_role_and_deadline(team, transport):  # noqa:F811
    spec = specification(team)
    with Client(URL, team.keys["m"][1], transport=transport) as manager:
        with pytest.raises(APIError) as error:
            manager._call(
                "POST",
                "sync/observations",
                spec
                | {
                    "deadline": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
                },
            )
        assert error.value.code == "deadline_passed"
        receipt = manager._call("POST", "sync/observations", spec)
    for who, status in (("a", 403), ("outsider", 403)):
        with Client(URL, team.keys[who][1], transport=transport) as client:
            with pytest.raises(APIError) as error:
                client._call("POST", "sync/observations", spec)
            assert error.value.status == status
    with Client(URL, team.keys["outsider"][1], transport=transport) as client:
        with pytest.raises(APIError) as error:
            client._call("GET", "sync/observations/" + receipt["id"])
        assert error.value.status == 404


def test_observation_request_rolls_back_task_and_journal_on_failure(
    team,  # noqa:F811
    transport,  # noqa:F811
    db,
    monkeypatch,
):
    from fastapi import HTTPException

    from backend.core import Context

    def counts():
        with db.begin() as conn:
            conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": team.org})
            resources = conn.execute(
                text(
                    "SELECT count(*) FROM resources WHERE org=:org "
                    "AND kind IN ('sync_task','observation_request_v1')"
                ),
                {"org": team.org},
            ).scalar_one()
            events = conn.execute(
                text("SELECT count(*) FROM sync_events WHERE org=:org"), {"org": team.org}
            ).scalar_one()
        return resources, events

    before = counts()
    create = Context.create

    def fail_after_task(self, kind, body, id=None):
        if kind == "observation_request_v1":
            raise HTTPException(503, "injected_storage_failure")
        return create(self, kind, body, id)

    monkeypatch.setattr(Context, "create", fail_after_task)
    with Client(URL, team.keys["m"][1], transport=transport) as manager:
        with pytest.raises(APIError) as error:
            manager._call("POST", "sync/observations", specification(team))
        assert error.value.status == 503
    assert counts() == before


def test_observation_from_an_explicit_plan_keeps_audit_scope_and_fences_task_revision(
    team,  # noqa:F811
    transport,  # noqa:F811
):
    from backend.core import issue
    from tests.independent.test_observation import example

    _, mixed_key = issue(team.org, "manager", ["audit", "sync"])
    _, foreign_key = issue("foreign-" + team.org, "manager", ["audit", "sync"])
    with (
        Client(URL, mixed_key, transport=transport) as manager,
        Client(URL, team.keys["m"][1], transport=transport) as sync_only,
        Client(URL, foreign_key, transport=transport) as foreign,
    ):
        ws = manager.sync("create_workspace", request_id="plan-ws", members=[team.id["m"]])[
            "workspace"
        ]
        other_ws = foreign.sync("create_workspace", request_id="plan-ws", members=[])["workspace"]
        plan = manager.plan_observations(example() | {"request_id": "choose"})
        measurement = plan["result"]["tree"]["name"]
        request = specification(team) | {
            "workspace": ws,
            "measurement": measurement,
            "plan_id": plan["id"],
        }
        no_observation = manager.plan_observations(example() | {"request_id": "stop", "horizon": 0})
        for client, payload, expected in [
            (sync_only, request, (403, "audit_required")),
            (foreign, request | {"workspace": other_ws}, (404, "not_found")),
            (manager, request | {"measurement": "unrelated"}, (409, "plan_measurement_mismatch")),
            (
                manager,
                request | {"plan_id": no_observation["id"]},
                (409, "plan_has_no_initial_observation"),
            ),
        ]:
            with pytest.raises(APIError) as err:
                client.request_observation(payload)
            assert (err.value.status, err.value.code) == expected
        receipt = manager.request_observation(request)
        assert manager.request_observation(request) == receipt
        assert not receipt["can_execute"]
        status = sync_only.observation_status(receipt["id"])
        assert status["contract"]["plan_id"] == plan["id"]
        assert status["contract"]["plan_input_sha256"] == plan["input_sha256"]
        assert status["task_state"] == "ready" and status["contract_current"]
        manager.sync(
            "revise_task",
            workspace=ws,
            request_id="revision",
            task=receipt["task"],
            revision=1,
            input_sha256="b" * 64,
        )
        assert not sync_only.observation_status(receipt["id"])["contract_current"]
