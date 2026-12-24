"""The executor runs an action only with a current Sync claim, a permit for its exact bytes and a sandbox."""

import subprocess
from uuid import uuid4

import pytest
from ais_client import Client

from integrations.executor import Action, Executor, Refused, Sandbox, tree_digest
from tests.api.test_sdk_products import URL, transport  # noqa: F401

IMAGE = "sha256:" + "1" * 64


class Docker:
    """Stands in for the docker binary: records each command, answers like a container that printed ok."""

    def __init__(self, up=True):
        self.calls, self.up, self.status = [], up, 0

    def __call__(self, argv, **_):
        self.calls.append(argv)
        if argv[1] == "version":
            return subprocess.CompletedProcess(argv, 0 if self.up else 1, b"27.0", b"")
        return subprocess.CompletedProcess(argv, self.status, b"ok\n", b"")

    @property
    def runs(self):
        return [c for c in self.calls if c[1] == "run"]


@pytest.fixture
def world(transport, tmp_path, monkeypatch):  # noqa: F811
    from backend.core import issue

    monkeypatch.setattr("integrations.executor.shutil.which", lambda _: "docker")
    org = uuid4().hex
    ids, keys = {}, {}
    for name, role, module in (
        ("lead", "manager", "sync"),
        ("a", "agent", "sync"),
        ("b", "agent", "sync"),
        ("boss", "manager", "audit"),
        ("second", "manager", "audit"),
        ("observer", "observer", "audit"),
    ):
        ids[name], keys[name] = issue(org, role, (module,))
    clients = {n: Client(URL, k, transport=transport) for n, k in keys.items()}
    sync = lambda who, op, **f: clients[who]._call(
        "POST", "sync", {"op": op, "request_id": uuid4().hex, **f}
    )
    ws = sync("lead", "create_workspace", members=[ids["a"], ids["b"]])["workspace"]
    (tmp_path / "data.csv").write_text("a,b\n1,2\n")
    sync("lead", "add_task", workspace=ws, task="build", input_sha256=tree_digest(tmp_path))
    ladder = clients["boss"].autonomy.create(
        {
            "request_id": "exec",
            "agent": ids["a"],
            "observer": ids["observer"],
            "capability": "build",
            "model_revision": "m1",
            "risk_ppm": 100_000,
            "alarm_run": 100,
            "evidence_ttl_seconds": 3600,
            "levels": [
                {
                    "name": "small",
                    "max_failure_ppm": 300_000,
                    "max_loss": 10,
                    "audit_ppm": 1_000_000,
                }
            ],
        }
    )["id"]

    def claim(who="a"):
        return sync(who, "claim_task", workspace=ws, task="build", revision=1, lease_seconds=60)[
            "epoch"
        ]

    def action(epoch, argv=("python", "-c", "print('ok')")):
        return Action(ws, "build", 1, epoch, IMAGE, argv, tree_digest(tmp_path))

    def permit(act):
        """A new ladder starts supervised: a second manager approves, never the requester."""
        p = clients["boss"].autonomy.request_permit(
            ladder,
            {
                "request_id": uuid4().hex,
                "action_sha256": act.digest(),
                "loss": 1,
                "reversible": True,
            },
        )
        if p["state"] == "awaiting_approval":
            p = clients["second"].autonomy.approve(ladder, p["id"])
        assert p["state"] == "authorized", p
        return p["id"]

    def executor(who="a", docker=None):
        docker = docker or Docker()
        return Executor(clients[who], clients["boss"], Sandbox(runner=docker)), docker

    yield {
        "ws": ws,
        "ladder": ladder,
        "claim": claim,
        "action": action,
        "permit": permit,
        "executor": executor,
        "sync": sync,
        "inputs": tmp_path,
        "clients": clients,
    }
    for c in clients.values():
        c.close()


def test_runs_once_in_the_sandbox_and_submits_with_the_epoch(world):
    act = world["action"](world["claim"]())
    run, docker = world["executor"]()
    report = run.run(world["ladder"], world["permit"](act), act, world["inputs"])
    assert report.refused is None and report.outcome.stdout == b"ok\n"
    assert (
        report.submitted["state"] == "submitted"
        and report.submitted["result_sha256"] == report.outcome.sha256
    )
    [argv] = docker.runs
    for flag in (
        ["--network", "none"],
        ["--read-only"],
        ["--cap-drop", "ALL"],
        ["--user", "65534:65534"],
        ["--security-opt", "no-new-privileges"],
        ["--pids-limit", "64"],
    ):
        assert any(argv[i : i + len(flag)] == flag for i in range(len(argv))), flag
    assert any(a.endswith("target=/input,readonly") for a in argv) and IMAGE in argv


def test_a_permit_runs_one_action_once_even_when_it_fails(world):
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    failing = Docker()
    failing.status = 3
    run, docker = world["executor"](docker=failing)
    report = run.run(world["ladder"], pid, act, world["inputs"])
    assert report.refused == "action_failed" and report.submitted is None
    with pytest.raises(Refused) as again:  # The claim is still current: the permit itself refuses.
        run.run(world["ladder"], pid, act, world["inputs"])
    assert again.value.code == "permit_unavailable" and len(docker.runs) == 1


def test_other_bytes_are_refused_before_running(world):
    epoch = world["claim"]()
    pid = world["permit"](world["action"](epoch))
    other = world["action"](epoch, ("sh", "-c", "rm -rf /input"))
    run, docker = world["executor"]()
    with pytest.raises(Refused) as refused:
        run.run(world["ladder"], pid, other, world["inputs"])
    assert refused.value.code == "action_mismatch" and docker.runs == []


def test_a_stale_claim_runs_nothing_and_keeps_the_permit(world):
    first = world["claim"]("a")
    world["sync"]("a", "release_task", workspace=world["ws"], task="build", revision=1, epoch=first)
    assert world["claim"]("b") == first + 1
    act = world["action"](first)
    pid = world["permit"](act)
    run, docker = world["executor"]("a")
    with pytest.raises(Refused) as refused:
        run.run(world["ladder"], pid, act, world["inputs"])
    assert refused.value.code == "stale_version" and docker.runs == []
    states = {
        p["id"]: p["state"]
        for p in world["clients"]["boss"].autonomy.permits(world["ladder"])["permits"]
    }
    assert states[pid] == "authorized"


def test_changed_inputs_or_no_sandbox_refuse(world):
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    run, docker = world["executor"](docker=Docker(up=False))
    with pytest.raises(Refused, match="sandbox_unavailable"):
        run.run(world["ladder"], pid, act, world["inputs"])
    (world["inputs"] / "data.csv").write_text("tampered")
    run, docker = world["executor"]()
    with pytest.raises(Refused, match="input_mismatch"):
        run.run(world["ladder"], pid, act, world["inputs"])
    assert docker.runs == []


def test_actions_must_pin_their_image():
    with pytest.raises(ValueError, match="pinned"):
        Action("a" * 32, "t", 1, 1, "python:3.13", ("python",), "0" * 64)
    act = Action("a" * 32, "t", 1, 1, IMAGE, ("python", "-V"), "0" * 64)
    assert Action.decode(act.encode()) == act
