import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from ais_client import APIError
from sqlalchemy import event

from integrations.agent_team import rotate
from integrations.agent_team.team import Team
from tests.api.test_agent_team import crew  # noqa:F401
from tests.api.test_sdk_products import transport  # noqa:F401


@pytest.mark.skipif(os.name != "nt", reason="DPAPI")
def test_stable_id_and_staged_recovery(db, crew, transport, monkeypatch):  # noqa:F811
    a, b = crew["codex1"], crew["claude"]
    b.send("private", to="codex1")
    lease = a.reserve(["demo"])
    with monkeypatch.context() as m:
        original = os.replace

        def fail(src, dst):
            if dst == a.path:
                raise OSError("interrupted")
            return original(src, dst)

        m.setattr(rotate.os, "replace", fail)
        with pytest.raises(OSError, match="interrupted"):
            rotate.rotate(db, a.path)
    with pytest.raises(APIError) as err:
        a.inbox()
    assert err.value.status == 401
    assert rotate.rotate(db, a.path) == a.me
    successor = Team(a.path, transport=transport)
    assert successor.inbox()["messages"][-1]["text"] == "private"
    successor.release(["demo"], epochs={"demo": lease["held"][0]["epoch"]})
    assert rotate.rotate(db, a.path) == a.me
    with pytest.raises(APIError):
        successor.inbox()


@pytest.mark.skipif(os.name != "nt", reason="DPAPI")
@pytest.mark.parametrize("phase", ["before", "after"])
@pytest.mark.parametrize("action", ["rotate", "revoke"])
def test_cutover(db, crew, phase, action):  # noqa:F811
    from backend.core import revoke

    agent = crew["codex1"]
    reached, release, attempted = Event(), Event(), Event()

    def pause(conn, cursor, statement, *args):
        if "AND NOT revoked FOR SHARE" in statement and "presented" in statement:
            reached.set()
            assert release.wait(10)

    def mark(conn, cursor, statement, *args):
        if "FOR UPDATE" in statement or "UPDATE api_keys SET revoked" in statement:
            attempted.set()

    hook = phase + "_cursor_execute"
    event.listen(db, hook, pause)
    event.listen(db, "before_cursor_execute", mark)
    with ThreadPoolExecutor(2) as pool:
        try:
            request = pool.submit(agent.inbox)
            assert reached.wait(6)
            attempted.clear()
            cut = (
                pool.submit(rotate.rotate, db, agent.path)
                if action == "rotate"
                else pool.submit(revoke, agent.me)
            )
            assert attempted.wait(5)
            if phase == "before":
                assert cut.result(5)
                release.set()
                with pytest.raises(APIError) as err:
                    request.result(5)
                assert err.value.status == 401
            else:
                assert not cut.done()
                if action == "rotate":
                    with pytest.raises(RuntimeError, match="in progress"):
                        rotate.rotate(db, agent.path)
                release.set()
                assert "messages" in request.result(5)
                assert cut.result(5)
        finally:
            release.set()
            event.remove(db, hook, pause)
            event.remove(db, "before_cursor_execute", mark)


@pytest.mark.skipif(os.name != "nt", reason="DPAPI")
def test_staging_failure_and_replay(db, crew, transport, monkeypatch):  # noqa:F811
    agent = crew["codex1"]

    def replay(a):
        return a._op("reserve", request_id="retry", resources=["replay"], lease_seconds=300)

    crew["claude"].add_task("T90", "rotation boundary")
    agent.claim("T90")
    agent.submit("T90", "before rotation")
    first = replay(agent)
    with monkeypatch.context() as m:

        def interrupt(*args):
            raise OSError("fsync failed")

        m.setattr(rotate.os, "fsync", interrupt)
        with pytest.raises(OSError, match="fsync failed"):
            rotate.rotate(db, agent.path)
    assert not agent.path.with_suffix(".rotation.pending").exists()
    assert replay(agent) == first
    rotate.rotate(db, agent.path)
    with pytest.raises(APIError) as err:
        replay(agent)
    assert err.value.status == 401
    successor = Team(agent.path, transport=transport)
    assert replay(successor) == first
    successor.request_review("T90", "claude")
    with pytest.raises(APIError) as err:
        successor.review("T90", "approve")
    assert err.value.code == "self_review"
    crew["claude"].review("T90", "approve")
