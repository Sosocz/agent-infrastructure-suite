"""Database-backed leases, retries, revocation and workflow isolation."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

H = "a" * 64
J = "b" * 64


@pytest.fixture
def team(db):
    from backend.core import issue
    from backend.main import app

    org = uuid4().hex
    keys = {
        name: issue(org, role, ["sync"])
        for name, role in {
            "m": "manager",
            "a": "agent",
            "b": "agent",
            "c": "reviewer",
            "d": "reader",
            "other": "agent",
        }.items()
    }
    keys["foreign"] = issue(uuid4().hex, "agent", ["sync"])
    keys["legacy"] = issue(org, "manager")
    with TestClient(app) as client:

        def send(actor, op, *, rid=None, code=200, **fields):
            url = "/v1/sync"
            headers = {"X-API-Key": keys[actor][1]}
            if op.startswith("/"):
                response = client.get(url + op, headers=headers)
            else:
                response = client.post(
                    url,
                    headers=headers,
                    json={"op": op, "request_id": rid or uuid4().hex, **fields},
                )
            assert response.status_code in ((code,) if isinstance(code, int) else code), (
                op,
                response.text,
            )
            return response.json()

        send.org, send.keys = org, keys
        space = send("m", "create_workspace", members=[keys[k][0] for k in "abcd"])["workspace"]
        send.space = space
        send.task = {"workspace": space, "task": "t"}
        send.path = f"/{space}/tasks/t"
        send("m", "add_task", **send.task, input_sha256=H)
        yield send


def test_fencing_and_review(team, db):
    from backend.core import revoke

    t = team.task
    v = t | {"revision": 1}
    lease = team("a", "claim_task", **v, rid="claim")
    assert team("a", "claim_task", **v, rid="claim") == lease
    assert (
        team("a", "claim_task", **v, rid="claim", lease_seconds=99, code=409)["detail"]
        == "request_id_conflict"
    )
    first = v | {"epoch": 1}
    team("b", "submit_result", **first, result_sha256=H, code=409)
    team("a", "heartbeat", **first)
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": team.org})
        conn.execute(
            text("""UPDATE resources SET body=jsonb_set(body,'{expires_at}',to_jsonb(clock_timestamp()-interval '1 second'))
          WHERE org=:org AND kind='sync_task' AND id=:id"""),
            {"org": team.org, "id": team.space + ".t"},
        )
    assert not team("d", team.path)["lease_active"]
    team("a", "heartbeat", **first, code=409)
    team("a", "submit_result", **first, result_sha256=H, code=409)
    assert team("b", "claim_task", **v)["epoch"] == 2
    team("a", "submit_result", **first, result_sha256=H, code=409)
    team("a", "submit_result", **v, epoch=2, result_sha256=H, code=409)
    second = v | {"epoch": 2}
    submitted = team("b", "submit_result", **second, result_sha256=H, rid="pub")
    assert submitted["state"] == "submitted"
    team("b", "submit_result", **second, result_sha256=J, code=409)
    team("b", "request_review", **second)
    team("b", "review", **second, result_sha256=H, verdict="approve", code=403)
    team("c", "review", **second, result_sha256=J, verdict="approve", code=409)
    assert team("c", "review", **second, result_sha256=H, verdict="approve")["state"] == "reviewed"
    assert team("b", "submit_result", **second, result_sha256=H, rid="pub") == submitted
    team("m", "revise_task", **v, input_sha256=J, code=409)
    revoke(team.keys["b"][0])
    team("b", "submit_result", **second, result_sha256=H, rid="pub", code=401)


def test_tenant_acl_revision_and_messages(team):
    t = team.task
    for actor, code in (("other", 404), ("foreign", 404), ("legacy", 403)):
        team(actor, team.path, code=code)
        team(actor, "claim_task", **t, revision=1, code=code)
    team("m", "create_workspace", members=[team.keys["foreign"][0]], code=422)
    team("d", "send_message", workspace=team.space, text="no", code=403)
    team("m", "add_task", workspace=team.space, task="child", dependencies=["t"], input_sha256=J)
    team("a", "claim_task", workspace=team.space, task="child", revision=1, code=409)
    team("a", "claim_task", **t, revision=1)
    team("m", "revise_task", **t, revision=1, input_sha256=J)
    team("a", "submit_result", **t, revision=1, epoch=1, result_sha256=H, code=409)
    assert team("b", "claim_task", **t, revision=2)["epoch"] == 2
    path = f"/{team.space}/messages"
    for _ in range(2):
        team("b", "send_message", workspace=team.space, text="untrusted", rid="msg")
    (first,) = team("a", path)["messages"]
    assert first["text"] == "untrusted" and first["sender"] == team.keys["b"][0]
    assert team("c", path + "?after=" + str(first["seq"]))["messages"] == []
    team("other", path, code=404)


def test_100_concurrent_claims(team):
    from backend.core import issue

    # Distinct credentials and simultaneous HTTP requests into one ASGI application.
    agents = [str(i) for i in range(100)]
    for actor in agents:
        team.keys[actor] = issue(team.org, "agent", ["sync"])
    space = team("m", "create_workspace", members=[team.keys[a][0] for a in agents])["workspace"]
    team("m", "add_task", workspace=space, task="race", input_sha256=H)
    gate = Barrier(100, timeout=20)

    def attempt(actor):
        gate.wait()
        return team(actor, "claim_task", workspace=space, task="race", revision=1, code=(200, 409))

    with ThreadPoolExecutor(100) as pool:
        results = list(pool.map(attempt, agents))
    assert sum(r.get("epoch") == 1 for r in results) == 1
    assert results.count({"detail": "not_available"}) == 99


def test_atomic_retry_and_rollback(team, db, monkeypatch):
    from fastapi import HTTPException

    from backend import billing

    def send(i):
        return team("a", "claim_task", **team.task, revision=1, rid="race")

    with monkeypatch.context() as m:

        def abort(ctx, module):
            raise HTTPException(429, "quota_exceeded")

        m.setattr(billing, "meter", abort)
        team("a", "claim_task", **team.task, revision=1, rid="race", code=429)
    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(send, range(10)))
    assert results == [results[0]] * 10 and results[0]["epoch"] == 1
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": team.org})
        params = {"org": team.org}
        assert conn.scalar(text("SELECT count(*) FROM sync_events WHERE org=:org"), params) == 3
        assert (
            conn.scalar(
                text("SELECT sum(count) FROM usage_counters WHERE org=:org AND module='sync'"),
                params,
            )
            == 3
        )
        assert not conn.execute(
            text("UPDATE sync_events SET op='bad' WHERE org=:org"), params
        ).rowcount
