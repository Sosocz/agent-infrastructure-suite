"""Windows-only supervisor tests. All processes, network calls and clocks are simulated."""

import sys
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows supervisor")


@pytest.mark.parametrize("host,authority", [("127.0.0.1", "127.0.0.1"), ("::1", "[::1]")])
def test_probe(monkeypatch, host, authority):
    from integrations.agent_team.service import supervisor as sup

    seen = []

    def probe(url, timeout):
        seen.append((url, timeout))
        return nullcontext(SimpleNamespace(status=200))

    monkeypatch.setattr(sup.urllib.request, "urlopen", probe)
    assert sup.healthy({"host": host, "port": 8790})
    assert seen == [(f"http://{authority}:8790/v1/health", 3)]


def test_postgres_probe_uses_configured_host(monkeypatch):
    from integrations.agent_team.service import supervisor as sup

    def connect(address, timeout):
        assert address == ("::1", 5432) and timeout == 1
        return nullcontext()

    def unavailable(*args, **kwargs):
        raise ConnectionRefusedError

    monkeypatch.setattr(sup, "socket", SimpleNamespace(create_connection=connect))
    assert sup.port_open("::1", 5432)
    monkeypatch.setattr(sup.socket, "create_connection", unavailable)
    assert not sup.port_open("::1", 5432)


def test_migration_error_does_not_log_command_output(monkeypatch):
    from integrations.agent_team.service import supervisor as sup

    output = []
    failed = SimpleNamespace(returncode=2, stderr=b"private-diagnostic")
    monkeypatch.setattr(sup, "log", output.append)
    monkeypatch.setattr(sup.subprocess, "run", lambda *a, **kw: failed)
    assert not sup.migrate({})
    assert output and "private-diagnostic" not in str(output)


def test_health_failures_restart_after_grace(monkeypatch, tmp_path):
    from integrations.agent_team.service import supervisor as sup

    statuses, started, stopped = [], [], []

    def start(cfg, env):
        proc = SimpleNamespace(pid=len(started) + 1, returncode=None)
        proc.poll = lambda: proc.returncode
        started.append(proc)
        return proc

    def stop(proc):
        stopped.append(proc.pid)
        proc.returncode = 1

    def status(**record):
        statuses.append(record)
        if record.get("api_pid") == 2 or len(statuses) > 10:
            (tmp_path / "stop.request").touch()

    clock = [0]

    def sleep(amount):
        clock[0] += amount

    checks = iter([False, False, False, True, False, False, False])
    for key, value in {
        "STATE": tmp_path,
        "CONFIG": tmp_path / "never.json",
        "database_url": lambda cfg: "unused",
        "time": SimpleNamespace(time=lambda: clock[0], sleep=sleep),
        "start_api": start,
        "stop_api": stop,
        "ensure_postgres": lambda *_: True,
        "migrate": lambda env: True,
        "healthy": lambda cfg: next(checks),
        "write_status": status,
    }.items():
        monkeypatch.setattr(sup, key, value)
    assert sup.serve() == 0
    assert [s["api_pid"] for s in statuses] == [1] * 7 + [None, 2, None]
    assert statuses[-1]["restarts"] == 1 and stopped == [1, 2]
