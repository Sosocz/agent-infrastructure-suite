"""T64. Observe server-side waits and recovery using only disposable Sync identities."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import Event
from time import monotonic, sleep

import pytest
from ais_client import APIError
from sqlalchemy import event, text

from integrations.agent_team import rotate
from integrations.agent_team.team import Team
from tests.api.test_agent_team import crew  # noqa: F401
from tests.api.test_sdk_products import transport  # noqa: F401

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI rotation")


def reserve(agent):
    return agent._op("reserve", request_id="stable", resources=["one"], lease_seconds=300)


def test_rotation_waits_for_admitted_mutation(db, crew, transport, monkeypatch):  # noqa: F811
    """Synchronize after admission but before the reservation or its receipt is written."""
    monkeypatch.setenv("AIS_RATE_KEY_PER_SECOND", "100")
    agent = crew["codex1"]
    entered, attempted, proceed = Event(), Event(), Event()
    pids = {}

    def intercept(conn, cursor, statement, *args):
        if "pg_advisory_xact_lock" in statement and "hashtextextended" in statement:
            pids["request"] = conn.connection.driver_connection.info.backend_pid
            entered.set()
            assert proceed.wait(12)
        elif "SELECT digest FROM api_keys" in statement and "FOR UPDATE" in statement:
            pids["rotation"] = conn.connection.driver_connection.info.backend_pid
            attempted.set()

    # SQLAlchemy iterates its listeners in the calling worker. Remove only after both exit.
    with ExitStack() as cleanup, ThreadPoolExecutor(2) as pool:
        event.listen(db, "before_cursor_execute", intercept)
        cleanup.callback(event.remove, db, "before_cursor_execute", intercept)
        try:
            request = pool.submit(reserve, agent)
            assert entered.wait(5)
            rotation = pool.submit(rotate.rotate, db, agent.path)
            assert attempted.wait(5)
            with db.connect() as observer:
                query = text("SELECT pg_blocking_pids(:pid)")
                deadline = monotonic() + 5
                while pids["request"] not in observer.scalar(query, {"pid": pids["rotation"]}):
                    assert not rotation.done() and monotonic() < deadline
                    sleep(0.02)
        finally:
            proceed.set()
        receipt = request.result(5)
        assert rotation.result(5) == agent.me

    with pytest.raises(APIError) as retired:
        reserve(agent)
    assert retired.value.status == 401
    successor = Team(agent.path, transport=transport)
    assert reserve(successor) == receipt
    assert receipt["held"] == [{"resource": "one", "epoch": 1}]
    with pytest.raises(APIError) as missing:
        successor.reserve(["one"])
    assert missing.value.status == 409
    epochs = {entry["resource"]: entry["epoch"] for entry in receipt["held"]}
    assert successor.reserve(["one"], epochs=epochs)["held"] == [{"resource": "one", "epoch": 2}]
    assert reserve(successor) == receipt
    with db.begin() as conn:
        org = json.loads(agent.path.read_bytes())["organization"]
        conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": org})
        args = {"source": agent.me, "org": org}
        assert (
            conn.scalar(
                text("SELECT count(*) FROM sync_events WHERE org=:org AND source=:source"), args
            )
            == 2
        )
        # Team.reserve performs an additional GET on Windows to check historical aliases.
        calls = conn.scalars(
            text("SELECT operation FROM usage_log WHERE org=:org AND source=:source"), args
        ).all()
        assert sum(op.startswith("POST sync ") for op in calls) == 2
    assert successor.reservations()["reservations"][0]["epoch"] == 2


@pytest.mark.parametrize("retire", [False, True])
def test_interrupted_after_staging_before_commit(db, crew, transport, retire):  # noqa: F811
    from backend.core import revoke

    agent = crew["codex1"]
    original = reserve(agent)

    def stop_update(conn, cursor, statement, *args):
        if "UPDATE api_keys SET digest=" in statement:
            raise OSError("test interruption before change")

    event.listen(db, "before_cursor_execute", stop_update)
    try:
        with pytest.raises(OSError, match="test interruption"):
            rotate.rotate(db, agent.path)
    finally:
        event.remove(db, "before_cursor_execute", stop_update)
    staged = agent.path.with_suffix(".rotation.pending")
    data = json.loads(staged.read_bytes())
    assert "sealed" in data and "keys" not in data and "account" not in data
    assert reserve(agent) == original
    if retire:
        assert revoke(agent.me)
        with pytest.raises(ValueError, match="inactive member"):
            rotate.rotate(db, agent.path)
        with pytest.raises(APIError) as denied:
            reserve(agent)
        assert denied.value.status == 401
        assert staged.exists()
    else:
        assert rotate.rotate(db, agent.path) == agent.me
        assert not staged.exists()
        assert reserve(Team(agent.path, transport=transport)) == original
        with pytest.raises(APIError) as denied:
            reserve(agent)
        assert denied.value.status == 401
