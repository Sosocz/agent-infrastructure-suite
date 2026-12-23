"""Four subprocesses acquire fenced leases against a disposable Agent Sync workspace."""

import sys
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from demos.loopback import local_server
from integrations.agent_supervisor.__main__ import Supervisor, controls
from integrations.agent_team.provision import provision
from integrations.agent_team.team import Team


def test_supervisor_workspace(db, tmp_path, monkeypatch):
    monkeypatch.setenv("AIS_DEV_MODE", "1")
    names = ["claude", "codex1", "codex2", "codex3"]
    fixture = tmp_path / "fixture.py"
    fixture.write_text("import sys\nassert 'existing Agent Sync claim' in sys.stdin.read()\n")
    with local_server() as api, ThreadPoolExecutor(4) as pool:
        provision(api, names, tmp_path, domain=uuid4().hex + ".invalid", roles=("agent",))
        manager = Team(tmp_path / "claude.json")
        state = tmp_path / "supervisor"
        state.mkdir()
        agents = {}
        policies = {}
        for i, name in enumerate(names):
            task = f"check-{i}"
            manager.add_task(task, "Test dispatch")
            policies[task] = {"skills": [name]}
            agents[name] = {
                "provider": "sim",
                "executable": sys.executable,
                "fixture": str(fixture),
                "seconds": 5,
                "max_turns": 1,
                "runs_per_day": 1,
                "tokens_per_day": 10,
                "skills": [name],
                "sync_config": str(tmp_path / (name + ".json")),
            }
            controls(state, name, "running")
        controls(state, "global", "running")
        supervisor = Supervisor(
            state,
            {
                "agents": agents,
                "tasks": policies,
                "sync_workspace": manager.workspace,
                "workspace": str(tmp_path),
            },
        )
        supervisor.tick(pool)
        assert len(supervisor.jobs) == 4
        claimed = manager.tasks()["tasks"]
        assert {t["owner_name"] for t in claimed} == set(names)
        for future, _, _ in supervisor.jobs.values():
            assert future.result(5)["exit"] == 0
        supervisor.reap()
        assert {t["state"] for t in manager.tasks()["tasks"]} == {"ready"}
        supervisor.tick(pool)
        assert not supervisor.jobs
