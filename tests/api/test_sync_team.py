"""Team extensions of Agent Sync (D-15): inbox, presence, reservations, hand-off. Real PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

H = "a" * 64


@pytest.fixture
def team(db):
    from backend.core import issue
    from backend.main import app

    org = uuid4().hex
    keys = {
        name: issue(org, role, ["sync"])
        for name, role in {"m": "manager", "a": "agent", "b": "agent", "c": "agent"}.items()
    }
    keys["outsider"] = issue(org, "agent", ["sync"])
    with TestClient(app) as client:

        def send(actor, op, *, rid=None, code=200, **fields):
            headers = {"X-API-Key": keys[actor][1]}
            if op.startswith("/"):
                response = client.get("/v1/sync" + op, headers=headers)
            else:
                body = {"op": op, "request_id": rid or uuid4().hex, **fields}
                response = client.post("/v1/sync", headers=headers, json=body)
            assert response.status_code == code, (op, response.text)
            return response.json()

        send.keys, send.org = keys, org
        send.id = {k: v[0] for k, v in keys.items()}
        send.ws = send("m", "create_workspace", members=[send.id[k] for k in "abc"])["workspace"]
        yield send


def test_direct_messages_inbox_and_durable_cursor(team):
    ws, ids = team.ws, team.id
    team("a", "send_message", workspace=ws, text="to everyone")
    team("a", "send_message", workspace=ws, text="for b only", to=ids["b"], kind="review_request")
    team("a", "send_message", workspace=ws, text="x", to=ids["outsider"], code=422)

    box_b = team("b", f"/{ws}/inbox")
    assert box_b["unread"] == 2
    assert [m["text"] for m in box_b["messages"]] == ["to everyone", "for b only"]
    assert box_b["messages"][1]["kind"] == "review_request"
    # c never sees the direct message, neither in its inbox nor in the history.
    assert [m["text"] for m in team("c", f"/{ws}/inbox")["messages"]] == ["to everyone"]
    assert "for b only" not in [m["text"] for m in team("c", f"/{ws}/messages")["messages"]]
    # The sender's own messages are not unread for it.
    assert team("a", f"/{ws}/inbox")["unread"] == 0

    # Reading is not acknowledging: a crash before ack keeps the messages.
    assert team("b", f"/{ws}/inbox")["unread"] == 2
    first = box_b["messages"][0]["seq"]
    team("b", "ack", workspace=ws, seq=first)
    assert team("b", f"/{ws}/inbox")["unread"] == 1
    # Cursors never move backwards, cannot skip ahead of existing messages, and retries replay.
    team("b", "ack", workspace=ws, seq=0)
    assert team("b", f"/{ws}/inbox")["cursor"] == first
    team("b", "ack", workspace=ws, seq=10**12, code=422)
    last = box_b["messages"][1]["seq"]
    receipt = team("b", "ack", workspace=ws, seq=last, rid="ack-1")
    assert team("b", "ack", workspace=ws, seq=last, rid="ack-1") == receipt
    assert team("b", f"/{ws}/inbox") == {"cursor": last, "unread": 0, "messages": []}


def test_presence_is_stated_and_activity_observed(team):
    ws, ids = team.ws, team.id
    team("a", "presence", workspace=ws, status="limited", note="usage limit until 15:00")
    team("b", "send_message", workspace=ws, text="hello")
    rows = {r["member"]: r for r in team("c", f"/{ws}/members")["members"]}
    assert rows[ids["a"]]["stated"]["status"] == "limited"
    assert rows[ids["b"]]["stated"] is None and rows[ids["b"]]["last_activity"]
    assert rows[ids["c"]]["last_activity"] is None
    team("outsider", f"/{ws}/members", code=404)


def test_reservations_are_exclusive_atomic_and_fenced(team, db):
    ws = team.ws
    got = team("a", "reserve", workspace=ws, resources=["backend/x.py", "docs/a.md"])
    assert {h["resource"]: h["epoch"] for h in got["held"]} == {"backend/x.py": 1, "docs/a.md": 1}
    # All-or-nothing: b gets nothing when one path is taken.
    team("b", "reserve", workspace=ws, resources=["docs/b.md", "docs/a.md"], code=409)
    live = team("c", f"/{ws}/reservations")["reservations"]
    assert sorted(r["resource"] for r in live) == ["backend/x.py", "docs/a.md"]
    # Even same-key renewal fences a delayed first release.
    team("a", "reserve", workspace=ws, resources=["docs/a.md"], code=409)
    again = team("a", "reserve", workspace=ws, resources=["docs/a.md"], epochs={"docs/a.md": 1})
    assert again["held"] == [{"resource": "docs/a.md", "epoch": 2}]
    team("b", "release", workspace=ws, resources=["docs/a.md"], code=409)
    team("a", "release", workspace=ws, resources=["docs/a.md"], epochs={"docs/a.md": 1}, code=409)
    team("a", "release", workspace=ws, resources=["docs/a.md"], epochs={"docs/a.md": 2})
    assert team("b", "reserve", workspace=ws, resources=["docs/a.md"])["held"][0]["epoch"] == 3
    # Expiry hands the path over; the new holder gets a higher epoch.
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": team.org})
        conn.execute(
            text("""UPDATE resources SET body=jsonb_set(body,'{expires_at}',
                    to_jsonb(clock_timestamp()-interval '1 second'))
                    WHERE kind='sync_reservation' AND body->>'resource'='backend/x.py'""")
        )
    assert team("c", "reserve", workspace=ws, resources=["backend/x.py"])["held"][0]["epoch"] == 2
    team("a", "release", workspace=ws, resources=["backend/x.py"], code=409)
    team("a", "reserve", workspace=ws, resources=["../etc"], code=422)


def test_concurrent_reservations_single_winner(team):
    ws = team.ws
    start = Barrier(3)

    def attempt(actor):
        start.wait()
        try:
            team(actor, "reserve", workspace=ws, resources=["shared/file.py", f"own/{actor}"])
            return actor
        except AssertionError:
            return None

    with ThreadPoolExecutor(3) as pool:
        winners = [w for w in pool.map(attempt, "abc") if w]
    assert len(winners) == 1
    owners = {r["resource"]: r["owner"] for r in team("a", f"/{ws}/reservations")["reservations"]}
    # The losers hold nothing, not even their uncontested path.
    assert set(owners) == {"shared/file.py", f"own/{winners[0]}"}


def test_release_task_hands_work_over_and_fences_the_old_owner(team):
    ws, ids = team.ws, team.id
    task = {"workspace": ws, "task": "t1"}
    team("m", "add_task", **task, input_sha256=H)
    lease = team("a", "claim_task", **task, revision=1)
    team("b", "release_task", **task, revision=1, epoch=lease["epoch"], code=409)
    team("a", "release_task", **task, revision=1, epoch=lease["epoch"])
    team(
        "a",
        "send_message",
        workspace=ws,
        text="t1 is yours",
        to=ids["b"],
        kind="handoff",
        task="t1",
    )
    taken = team("b", "claim_task", **task, revision=1)
    assert taken["epoch"] == lease["epoch"] + 1
    # The old owner's token is dead.
    team("a", "submit_result", **task, revision=1, epoch=lease["epoch"], result_sha256=H, code=409)
    states = {t["task"]: t for t in team("c", f"/{ws}/tasks")["tasks"]}
    assert states["t1"]["owner"] == ids["b"] and states["t1"]["lease_active"]
    handoff = team("b", f"/{ws}/inbox")["messages"][-1]
    assert (handoff["kind"], handoff["task"]) == ("handoff", "t1")
