"""Black-box Sync with a real PostgreSQL wait crossing the expiry boundary."""

import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text


def test_pre_expiry_submit_waits_past_expiration_then_cannot_publish(db):
    from backend.core import issue, revoke
    from backend.main import app

    org = uuid4().hex
    keys = [issue(org, role, ("sync",)) for role in ("manager", "agent", "agent", "reviewer")]
    try:
        with TestClient(app) as client, ThreadPoolExecutor(1) as pool:

            def post(actor, op, request_id, expected=200, **args):
                result = client.post(
                    "/v1/sync",
                    headers={"X-API-Key": keys[actor][1]},
                    json={"op": op, "request_id": request_id, **args},
                )
                assert result.status_code == expected, (op, result.status_code, result.text)
                return result.json()

            ws = post(0, "create_workspace", "ws", members=[kid for kid, _ in keys])["workspace"]
            task = {"workspace": ws, "task": "job"}
            post(0, "add_task", "new", input_sha256="1" * 64, **task)
            task["revision"] = 1
            old = post(1, "claim_task", "first", lease_seconds=2, **task)
            assert old["epoch"] == 1
            prior = {**task, "epoch": 1, "result_sha256": "a" * 64}
            with db.begin() as conn:
                conn.execute(text("SELECT set_config('suite.org', :o,true)"), {"o": org})
                expiry = conn.scalar(
                    text("""SELECT (body->>'expires_at')::timestamptz
                    FROM resources WHERE kind='sync_task' AND org=:o AND id=:i FOR UPDATE"""),
                    {"o": org, "i": ws + ".job"},
                )
                assert expiry
                late = pool.submit(post, 1, "submit_result", "late", 409, **prior)
                for _ in range(150):
                    waiting = conn.scalar(
                        text("""SELECT EXISTS(
                        SELECT FROM pg_stat_activity WHERE pg_backend_pid()=ANY(pg_blocking_pids(pid))
                    )""")
                    )
                    if waiting:
                        break
                    conn.execute(text("SELECT pg_stat_clear_snapshot()"))
                    time.sleep(0.01)
                assert waiting, "The request must enter the PostgreSQL lock queue"
                seconds = (expiry - conn.scalar(text("SELECT clock_timestamp()"))).total_seconds()
                assert seconds > 0
                time.sleep(seconds + 0.03)
            assert late.result(timeout=10)["detail"] == "lease_lost"
            replacement = post(2, "claim_task", "second", **task)
            assert replacement["epoch"] == 2
            assert post(1, "claim_task", "first", lease_seconds=2, **task) == old
            post(1, "submit_result", "late", 409, **prior)
            post(1, "heartbeat", "stale", 409, epoch=1, **task)
            new = {**task, "epoch": 2}
            proof = {**new, "result_sha256": "b" * 64}
            original = post(2, "submit_result", "publish", **proof)
            post(2, "request_review", "review", **new)
            approved = post(3, "review", "decision", verdict="approve", **proof)
            assert approved["state"] == "reviewed"
            assert post(2, "submit_result", "publish", **proof) == original
            post(2, "submit_result", "publish", 409, **{**proof, "result_sha256": "c" * 64})
            with db.begin() as conn:
                conn.execute(text("SELECT set_config('suite.org', :o,true)"), {"o": org})
                rows = conn.execute(
                    text("""SELECT source,receipt->>'result_sha256' FROM sync_events
                   WHERE org=:o AND op='submit_result'"""),
                    {"o": org},
                ).all()
                assert rows == [(keys[2][0], "b" * 64)]
                assert (
                    conn.scalar(text("SELECT count(*) FROM usage_log WHERE org=:o"), {"o": org})
                    == 7
                )
    finally:
        for kid, _ in keys:
            revoke(kid)
