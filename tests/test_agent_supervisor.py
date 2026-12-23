import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from integrations.agent_supervisor.__main__ import Supervisor, atomic, controls, singleton


class FakeSync:
    def __init__(self, tasks, name):
        self.tasks, self.name = tasks, name

    def snapshot(self):
        return list(self.tasks.values()), []

    def claim(self, name, seconds):
        task = self.tasks[name]
        assert task["state"] == "ready"
        task.update(state="leased", lease_active=True, epoch=task["epoch"] + 1)
        return task

    def release(self, name):
        self.tasks[name].update(state="ready", lease_active=False)


def test_four_processes_quota_and_recovery(tmp_path):
    fixture = tmp_path / "process.py"
    fixture.write_text(
        "import sys, json, time, os\n"
        "prompt=sys.stdin.read()\n"
        "print(json.dumps({'type':'thread.started','thread_id':'01234567-aaaa-4444-bbbb-0123456789ab'}),flush=True)\n"
        "if 'task limited.' in prompt:\n"
        " print(json.dumps({'type':'rate_limit_event','rate_limit_info':{'status':'rejected','resetsAt':time.time()+1}}),flush=True)\n"
        "print(json.dumps({'type':'turn.completed','usage':{'input_tokens':2,'output_tokens':3}}),flush=True)\n"
        "time.sleep(.12)\n"
    )
    agents = {}
    tasks = {}
    rules = {}
    for i, name in enumerate(("claude", "codex1", "codex2", "codex3")):
        controls(tmp_path, name, "running")
        tid = ("limited", "handover", "other", "last")[i]
        agents[name] = {
            "provider": "sim",
            "fixture": str(fixture),
            "executable": sys.executable,
            "seconds": 5,
            "max_turns": 1,
            "runs_per_day": 2,
            "tokens_per_day": 30,
            "skills": [name, "handover"] if i == 2 else [name],
            "sync_config": "fake",
            "quota_status_file": str(tmp_path / (name + ".quota")),
        }
        rules[tid] = {"skills": ["handover"] if i == 1 else [name]}
        if i == 1:
            agents[name]["skills"].append("handover")
        tasks[tid] = {"task": tid, "state": "ready", "revision": 1, "epoch": 0, "dependencies": []}
    controls(tmp_path, "global", "running")
    cfg = {"agents": agents, "tasks": rules, "workspace": str(tmp_path)}
    supervisor = Supervisor(tmp_path, cfg, lambda p, n: FakeSync(tasks, n))
    with ThreadPoolExecutor(4) as pool:
        supervisor.tick(pool)
        assert len(supervisor.jobs) == 4
        for future, _, _ in supervisor.jobs.values():
            assert future.result(5)["exit"] == 0
        supervisor.reap()
        assert {d["tokens"] for d in supervisor.state.values()} == {5}
        limited = supervisor.state["claude"]
        assert limited["status"] == "limited"
        controls(tmp_path, "global", "paused")
        supervisor.tick(pool)
        assert not supervisor.jobs
        controls(tmp_path, "global", "running")
        supervisor.tick(pool)
        assert "codex2" in supervisor.jobs and "claude" not in supervisor.jobs
        assert supervisor.state["codex2"]["task"] == "handover"
        assert not supervisor.ready("claude", agents["claude"], limited)
        limited["reset_at"] = time.time() - 1
        atomic(tmp_path / "claude.quota", {"available": True, "checked_at": time.time()})
        assert supervisor.ready("claude", agents["claude"], limited)
        for future, _, _ in supervisor.jobs.values():
            future.result(5)
        supervisor.reap()
    data = supervisor.state["codex3"]
    data.update(status="running")
    supervisor.save("codex3")
    recovered = Supervisor(tmp_path, cfg, lambda p, n: FakeSync(tasks, n))
    assert recovered.state["codex3"]["status"] == "uncertain"
    assert not recovered.ready("codex3", agents["codex3"], recovered.state["codex3"])
    with singleton(tmp_path / "lock"), pytest.raises(OSError), singleton(tmp_path / "lock"):
        pass


def test_provider_detection_and_session_resume():
    from integrations.agent_supervisor.providers import events, session_id

    outcome = {"limited": False}
    events({"type": "message", "message": "quota limit in ordinary content"}, outcome)
    assert not outcome["limited"]
    events({"type": "error", "error": {"code": "usage_limit_reached"}}, outcome)
    assert outcome["limited"]
    assert session_id("--last") is None
