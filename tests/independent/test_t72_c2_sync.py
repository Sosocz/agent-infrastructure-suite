"""T72-C2 independent fencing, ordered SQL, local continuity and idempotence."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from ais_client import APIError
from fastapi.testclient import TestClient
from sqlalchemy import event

from integrations.agent_team.team import Team, TeamError
from tests.api.test_agent_team import crew  # noqa: F401
from tests.api.test_sdk_products import transport  # noqa: F401
from tests.api.test_sync_team import team  # noqa: F401
from tests.independent.test_release_v6 import expire


def test_max_batch_one_renewal_fences_old_release_and_replays(team, db):  # noqa: F811
    from backend.main import app

    labels = [f"tasks/{i:02}" for i in range(64)]
    scope = {"workspace": team.ws, "resources": labels}
    first = team("a", "reserve", rid="first", **scope)
    assert first["held"] == [{"resource": k, "epoch": 1} for k in labels]
    gate = Barrier(2, timeout=10)
    requests = [
        {
            "workspace": team.ws,
            "op": "reserve",
            "request_id": f"renew{i}",
            "resources": order,
            "epochs": dict.fromkeys(labels, 1),
        }
        for i, order in enumerate((labels, labels[::-1]))
    ]

    def renew(spec):
        gate.wait()
        return client.post("/v1/sync", json=spec)

    with TestClient(app, headers={"X-API-Key": team.keys["a"][1]}) as client:
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(renew, requests))
        assert sorted(r.status_code for r in replies) == [200, 409]
        win = next(i for i, reply in enumerate(replies) if reply.status_code == 200)
        won = replies[win].json()
        assert won["held"] == [{"resource": k, "epoch": 2} for k in labels]
        assert client.post("/v1/sync", json=requests[win]).json() == won
    assert team("a", "reserve", rid="first", **scope) == first
    epochs = dict.fromkeys(labels, 2)
    team("a", "release", epochs=epochs | {labels[-1]: 1}, code=409, **scope)
    expire(db, team, labels[-1])
    team("a", "reserve", epochs=epochs, code=409, **scope)
    team("a", "release", epochs=epochs, code=409, **scope)
    live = team("a", f"/{team.ws}/reservations")["reservations"]
    assert {row["resource"]: row["epoch"] for row in live} == dict.fromkeys(labels[:-1], 2)
    replacement = team("b", "reserve", workspace=team.ws, resources=[labels[-1]])
    assert replacement["held"] == [{"resource": labels[-1], "epoch": 3}]


def test_batch_sql_constant_and_sorted_including_nonlexical_hashes(db):
    from backend.core import Context, issue
    from backend.modules import sync

    org = uuid4().hex
    source = issue(org, "agent", ["sync"])[0]

    for count in (1, 32, 64):
        labels = [f"case-{count}-{i}" for i in reversed(range(count))]
        with db.begin() as conn:
            ctx = Context(conn, org, source, "agent", ["sync"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            queries = []

            def log(conn, cursor, statement, *args, queries=queries):
                queries.append(statement)

            event.listen(conn, "before_cursor_execute", log)
            command = sync.Reserve(
                op="reserve", request_id=uuid4().hex, workspace="a" * 32, resources=labels
            )
            try:
                result = sync.reserve(ctx, command)
            finally:
                event.remove(conn, "before_cursor_execute", log)
            assert [r["resource"] for r in result["held"]] == sorted(labels)
            # Five statements including set_config, independent of the number of labels.
            assert len(queries) == 4
            assert sum("FOR UPDATE" in statement for statement in queries) == 1


def test_concurrent_claim_checkpoints_preserve_other_tasks_and_fence_same_identity(
    crew,  # noqa: F811
    transport,  # noqa: F811
):
    boss = crew["claude"]
    worker = crew["codex1"]
    jobs = ("j1", "j2", "j3", "j4")
    for name in jobs:
        boss.add_task(name, "same identity concurrent tasks")
    workers = [Team(worker.path, transport=transport) for _ in jobs]
    gate = Barrier(len(jobs), timeout=12)

    def start(args):
        instance, name = args
        gate.wait()
        return instance.claim(name)["epoch"]

    with ThreadPoolExecutor(len(jobs)) as pool:
        assert list(pool.map(start, zip(workers, jobs, strict=True))) == [1] * len(jobs)
    restarted = Team(worker.path, transport=transport)
    assert set(restarted._state()["claims"]) == set(jobs)
    restarted.release_task("j1")
    assert restarted.claim("j1")["epoch"] == 2
    # Deliver the old checkpoint *after* replacement. A process holding
    # epoch 1 may neither publish nor remove the new worker's checkpoint.
    stale = workers[0]
    old = {"revision": 1, "epoch": 1}
    stale._checkpoint("j1", old)
    stale._checkpoint("j1", old, released=True)
    for act in (stale.heartbeat, stale.release_task, lambda k: stale.submit(k, "old")):
        with pytest.raises((APIError, TeamError)):
            act("j1")
    resumed = Team(worker.path, transport=transport)
    assert set(resumed._state()["claims"]) == set(jobs)
    assert resumed.heartbeat("j1")["epoch"] == 2
    assert resumed.submit("j1", "current")["state"] == "submitted"
