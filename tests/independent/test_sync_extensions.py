"""T40: wait across a lease expiry, ordered overlapping writes, monotone cursors."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

from sqlalchemy import text

from tests.api.test_sync_team import team  # noqa: F401


def test_expiry_while_waiting_for_other_path(team, db, monkeypatch):  # noqa: F811
    from backend.modules import sync

    ws = team.ws
    team("a", "reserve", workspace=ws, resources=["z", "a"])
    entered = Event()
    original = sync.lock_reservations

    def signal(*args, **kwargs):
        entered.set()
        return original(*args, **kwargs)

    monkeypatch.setattr(sync, "lock_reservations", signal)
    with ThreadPoolExecutor(1) as pool:
        with db.begin() as conn:
            conn.execute(text("SELECT set_config('suite.org', :o,true)"), {"o": team.org})
            # Use server time. Force both leases to expire while b waits to lock the first.
            conn.execute(
                text("""UPDATE resources SET body=jsonb_set(body,'{expires_at}',
                to_jsonb(clock_timestamp()+interval '1 second'))
                WHERE org=:o AND kind='sync_reservation'"""),
                {"o": team.org},
            )
            pending = pool.submit(team, "b", "reserve", workspace=ws, resources=["a", "z"])
            assert entered.wait(5)
            conn.execute(text("SELECT pg_sleep(1.05)"))
        result = pending.result(timeout=10)
        assert [x["epoch"] for x in result["held"]] == [2, 2]
    team("a", "release", workspace=ws, resources=["a", "z"], code=409)


def test_one_winner_for_reversed_resource_order(team):  # noqa: F811
    from fastapi.testclient import TestClient

    from backend.core import issue, revoke
    from backend.main import app

    keys = [issue(team.org, "agent", ["sync"]) for _ in range(100)]
    try:
        ws = team("m", "create_workspace", members=[k for k, _ in keys])["workspace"]
        gate = Barrier(100, timeout=20)

        def reserve(i):
            gate.wait()
            order = ["x", "z"] if i % 2 else ["z", "x"]
            res = client.post(
                "/v1/sync",
                headers={"X-API-Key": keys[i][1]},
                json={"op": "reserve", "workspace": ws, "request_id": "one", "resources": order},
            )
            if res.status_code == 200:
                return res.json()
            assert res.status_code == 409 and res.json() == {"detail": "reserved"}
            return None

        with TestClient(app) as client, ThreadPoolExecutor(100) as pool:
            rows = list(pool.map(reserve, range(100)))
        winners = [r for r in rows if r]
        assert len(winners) == 1
        assert {x["resource"] for x in winners[0]["held"]} == {"x", "z"}
    finally:
        for key, _ in keys:
            revoke(key)


def test_parallel_inbox_order_and_ack(team):  # noqa: F811
    ws = team.ws

    def send(i):
        team("ab"[i % 2], "send_message", workspace=ws, to=team.id["c"], text=f"entry{i}")

    with ThreadPoolExecutor(12) as pool:
        list(pool.map(send, range(30)))
        messages = team("c", f"/{ws}/inbox")["messages"]
        seqs = [m["seq"] for m in messages]
        assert seqs == sorted(set(seqs)) and len(seqs) == 30
        assert {m["text"] for m in messages} == {f"entry{i}" for i in range(30)}
        assert team("m", f"/{ws}/messages")["messages"] == []
        list(pool.map(lambda s: team("c", "ack", workspace=ws, seq=s), reversed(seqs)))
        assert team("c", f"/{ws}/inbox") == {"cursor": max(seqs), "unread": 0, "messages": []}
