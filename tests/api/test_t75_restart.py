"""T75: stop Pulse after a success, revoke in Verify, restart, replay the old receipt twice."""

import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

from tests.api.test_t75_pulse_verify import World, pct


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, port):
        self.port, self.proc = port, None

    def start(self):
        env = os.environ | {"DATABASE_URL": os.environ["TEST_DATABASE_URL"]}
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--no-access-log",
            ],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        for _ in range(200):
            try:
                httpx.get(f"http://127.0.0.1:{self.port}/v1/health", timeout=0.5)
                return
            except httpx.HTTPError:
                if self.proc.poll() is not None:
                    raise RuntimeError(self.proc.stderr.read().decode()[-2000:])
                time.sleep(0.1)
        raise RuntimeError("server did not start")

    def stop(self):
        self.proc.terminate()
        self.proc.wait(30)


@pytest.fixture
def server(db):
    s = Server(free_port())
    s.start()
    yield s
    if s.proc.poll() is None:
        s.stop()


def test_restart_replay_does_not_recredit(server):
    w = World(url=f"http://127.0.0.1:{server.port}")
    job = w.mission("u1", "success")
    sid = w.session(["u1", "u2"])
    receipt = w.observe(sid, "u1", job)
    before = w.pman.pulse.capability_status(sid)
    assert pct(before) == [50, 100]

    server.stop()  # Pulse is down while Verify revokes (same database, another process)
    from ais_client import Client
    from fastapi.testclient import TestClient

    from backend.main import app
    from tests.api.test_sdk_products import Bridge

    with TestClient(app) as transport:
        key = w.keys[("manager", "verify")]
        with Client("http://127.0.0.1", key, transport=Bridge(transport)) as verify:
            verify.verify.revoke(job, "runner-compromised")
    server.start()

    assert w.observe(sid, "u1", job) == receipt
    assert w.observe(sid, "u1", job) == receipt
    after = w.pman.pulse.capability_status(sid)
    assert pct(after) == [0, 100] and after["counts"]["revoked"] == 1
    past = w.pman.pulse.capability_status(sid, as_of_us=before["as_of_us"])
    assert pct(past) == [50, 100]
    kinds = [e["kind"] for e in w.pman.pulse.capability_history(sid)["events"]]
    assert kinds == ["arrival", "revocation"]
