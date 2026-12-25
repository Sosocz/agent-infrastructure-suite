"""The executor runs an action only with a current Sync claim, a permit for its exact bytes and a sandbox."""

import subprocess
from concurrent.futures import Future
from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import uuid4

import httpx
import pytest
from ais_client import Client
from sqlalchemy import text

from integrations.executor import Action, Executor, FlowControl, Refused, Sandbox, tree_digest
from tests.api.test_sdk_products import URL, transport  # noqa: F401

IMAGE = "sha256:" + "1" * 64


class Docker:
    """Stands in for the docker binary: records each command, answers like a container that printed ok.

    With ``lasts``, the container keeps running until that many polls went by while it was not suspended.
    ``orders_lost`` pause or unpause orders are applied, but their client reports a failure.
    """

    def __init__(self, up=True, lasts=0, status=0, output=b"ok\n", orders_lost=0):
        self.calls, self.up, self.lasts, self.status = [], up, lasts, status
        self.time, self.paused, self.removed, self.hook = 0.0, False, False, lambda: None
        self.returncode, self.stdout, self.orders_lost = None, BytesIO(output), orders_lost

    def __call__(self, argv, **_):
        self.calls.append(argv)
        verb, code, out = argv[1], 0 if self.up else 1, b""
        if verb in ("pause", "unpause"):
            code = int(self.paused == (verb == "pause"))  # Docker refuses an order without effect
            self.paused = verb == "pause"
            if self.orders_lost:
                self.orders_lost, code = self.orders_lost - 1, 1
        elif verb == "inspect":
            out = b"true\n" if self.paused else b"false\n"
        elif verb == "version":
            out = b"27.0"
        self.removed |= verb == "rm"
        return subprocess.CompletedProcess(argv, code, out, b"")

    def popen(self, argv, **_):
        self.calls.append(argv)
        return self

    def wait(self, timeout=None):
        if self.removed:
            return self.returncode
        if self.lasts <= 0:
            self.returncode = self.status
            return self.status
        self.time += 1
        self.lasts -= not self.paused
        self.hook()
        raise subprocess.TimeoutExpired("docker", timeout)

    def sandbox(self, **options):
        return Sandbox(runner=self, popen=self.popen, clock=lambda: self.time, **options)

    def did(self, verb):
        return [c for c in self.calls if c[1] == verb]

    @property
    def runs(self):
        return self.did("run")


def at_once(call, *args):
    """Runs a supervision request in place, so that the simulated clock decides the order of events."""
    done = Future()
    try:
        done.set_result(call(*args))
    except Exception as error:  # noqa: BLE001 - handed over like a thread would
        done.set_exception(error)
    return done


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
        wait = lambda seconds: setattr(docker, "time", docker.time + seconds)
        options = {"lease_seconds": 60, "submit": at_once, "sleep": wait}
        return Executor(clients[who], clients["boss"], docker.sandbox(), **options), docker

    yield {
        "org": org,
        "ids": ids,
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
    run, docker = world["executor"](docker=Docker(status=3))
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


def expire(world, db):
    """Let the lease of the task end, as if the last confirmation were old."""
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": world["org"]})
        conn.execute(
            text(
                "UPDATE resources SET body=jsonb_set(body,'{expires_at}',"
                "to_jsonb((now()-interval '1 second')::text)) WHERE org=:org AND kind='sync_task'"
            ),
            {"org": world["org"]},
        )


def test_the_lease_is_renewed_while_the_action_runs(world):
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    run, docker = world["executor"](docker=Docker(lasts=55))
    beats, original = [], run._sync
    run._sync = lambda op, *a, **f: (beats.append((docker.time, op)), original(op, *a, **f))[1]
    report = run.run(world["ladder"], pid, act, world["inputs"])
    assert report.submitted["state"] == "submitted"
    assert [b for b in beats if b[1] == "heartbeat"] == [
        (t, "heartbeat") for t in (0.0, 20.0, 40.0)
    ]


def test_a_claim_taken_over_stops_the_running_process(world, db):
    act = world["action"](world["claim"]("a"))
    pid = world["permit"](act)
    docker = Docker(lasts=10_000)

    def taken():
        if docker.time == 5:
            expire(world, db)
            world["claim"]("b")

    docker.hook = taken
    run, _ = world["executor"](docker=docker)
    report = run.run(world["ladder"], pid, act, world["inputs"])
    assert (report.refused, report.outcome.stopped) == ("stale_version", "stale_version")
    assert docker.time == 20 and docker.removed and report.submitted is None


def test_an_unreachable_server_stops_the_process_when_the_lease_ends(world):
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    run, docker = world["executor"](docker=Docker(lasts=10_000))
    original = run._sync

    def cut(op, *a, **f):
        if docker.time > 0:
            raise httpx.ConnectError("down")
        return original(op, *a, **f)

    run._sync, run.sandbox.timeout = cut, 3600
    report = run.run(world["ladder"], pid, act, world["inputs"])
    assert report.refused == "lease_unconfirmed" and docker.time == 60 and docker.removed


def flow(world):
    lead = world["clients"]["lead"]
    later = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    tree = lead.create_flow_tree(
        {"request_id": "f", "flow": "root", "rights": [], "budget": 0, "deadline": later}
    )["tree"]
    lead.flow_operation(
        tree,
        {
            "op": "spawn",
            "parent": "root",
            "child": "work",
            "epoch": 1,
            "rights": [],
            "budget": 0,
            "holder": world["ids"]["a"],
        },
    )
    return tree, lambda who, **op: world["clients"][who].flow_operation(
        tree, {"flow": "work", **op}
    )


def test_a_preempted_flow_freezes_the_process_and_its_resumption_thaws_it(world):
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    tree, op = flow(world)
    docker = Docker(lasts=30)

    def script():
        if docker.time == 5:
            op("lead", op="preempt", via="root", epoch=1, heirs=[world["ids"]["a"]])
        if docker.time == 25:
            state = world["clients"]["a"].flow_tree(tree)["flows"]["work"]
            op(
                "a",
                op="resume",
                epoch=state["epoch"],
                continuation_sha256=state["continuation_sha256"],
            )

    docker.hook = script
    run, _ = world["executor"](docker=docker)
    control = FlowControl(world["clients"]["a"], tree, "work")
    report = run.run(world["ladder"], pid, act, world["inputs"], control)
    assert report.submitted["state"] == "submitted"
    assert len(docker.did("pause")) == len(docker.did("unpause")) == 1
    assert report.outcome.suspended_seconds == 20


def test_a_flow_that_came_back_after_an_heir_still_ends_the_process(world):
    """Preempted, resumed by an heir and given back between two readings: the old process must not go on."""
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    tree, op = flow(world)
    a, b = world["ids"]["a"], world["ids"]["b"]

    def hand_over(heir, who):
        op("lead", op="preempt", via="root", epoch=1, heirs=[heir])
        state = world["clients"][who].flow_tree(tree)["flows"]["work"]
        sha = state["continuation_sha256"]
        op(who, op="resume", epoch=state["epoch"], continuation_sha256=sha)

    docker = Docker(lasts=10_000)
    docker.hook = lambda: docker.time == 5 and (hand_over(b, "b"), hand_over(a, "a"))
    run, _ = world["executor"](docker=docker)
    control = FlowControl(world["clients"]["a"], tree, "work")
    report = run.run(world["ladder"], pid, act, world["inputs"], control)
    assert (report.refused, docker.time) == ("flow_taken_over", 5)


def test_an_action_never_starts_for_a_flow_held_by_another_agent(world):
    act = world["action"](world["claim"]("b"))
    pid = world["permit"](act)
    tree, _ = flow(world)  # held by a
    run, docker = world["executor"]("b")
    control = FlowControl(world["clients"]["b"], tree, "work")
    with pytest.raises(Refused, match="flow_taken_over"):
        run.run(world["ladder"], pid, act, world["inputs"], control)
    assert docker.runs == []
    assert run.run(world["ladder"], pid, act, world["inputs"]).submitted  # the permit was not spent


@pytest.mark.parametrize(
    "change, code", [("cancel", "flow_closed"), ("preempt", "flow_not_running")]
)
def test_a_flow_changed_before_the_start_spends_no_permit(world, change, code):
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    tree, op = flow(world)
    control = FlowControl(world["clients"]["a"], tree, "work")
    heirs = {"heirs": [world["ids"]["a"]]} if change == "preempt" else {}
    op("lead", op=change, via="root", epoch=1, **heirs)
    run, docker = world["executor"]()
    with pytest.raises(Refused, match=code):
        run.run(world["ladder"], pid, act, world["inputs"], control)
    assert docker.runs == [] and run.run(world["ladder"], pid, act, world["inputs"]).submitted


def test_a_wrong_label_is_refused_before_anything_starts():
    with pytest.raises(ValueError, match="invalid label"):
        Sandbox(labels={"Team": "x"})


def test_a_cancelled_flow_ends_the_process(world):
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    tree, op = flow(world)
    docker = Docker(lasts=10_000)
    docker.hook = lambda: docker.time == 5 and op("lead", op="cancel", via="root", epoch=1)
    run, _ = world["executor"](docker=docker)
    control = FlowControl(world["clients"]["a"], tree, "work")
    report = run.run(world["ladder"], pid, act, world["inputs"], control)
    assert report.refused == "flow_closed" and docker.time == 5 and docker.removed
    with pytest.raises(Refused, match="flow_not_running"):
        FlowControl(world["clients"]["a"], tree, "work")


def test_a_server_that_hangs_cannot_delay_the_end_of_the_lease(world):
    """The renewal never answers: the process ends with its lease, not with the request."""
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    run, docker = world["executor"](docker=Docker(lasts=10_000))
    run.submit, run.sandbox.timeout = lambda *_: Future(), 3600
    report = run.run(world["ladder"], pid, act, world["inputs"])
    assert report.refused == "lease_unconfirmed" and docker.time == 60 and docker.removed


@pytest.mark.parametrize("answered", [False, True])
def test_a_result_survives_a_short_outage(world, answered):
    """Submitted again with the same request, whether or not AIS had received the first one."""
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    run, docker = world["executor"]()
    original, failures = run._sync, []

    def cut(op, *a, **f):
        if op == "submit_result" and len(failures) < 3:
            failures.append(original(op, *a, **f) if answered else None)
            raise httpx.ReadTimeout("late")
        return original(op, *a, **f)

    run._sync = cut
    report = run.run(world["ladder"], pid, act, world["inputs"])
    assert report.submitted["state"] == "submitted" and docker.time == 3


def test_a_result_never_confirmed_is_reported_not_raised(world):
    act = world["action"](world["claim"]())
    pid = world["permit"](act)
    run, docker = world["executor"]()
    original = run._sync

    def cut(op, *a, **f):
        if op == "submit_result":
            raise httpx.ConnectError("down")
        return original(op, *a, **f)

    run._sync = cut
    report = run.run(world["ladder"], pid, act, world["inputs"])
    assert (report.submitted, report.refused) == (None, "result_unconfirmed")
    assert report.outcome.stdout == b"ok\n" and docker.time == 60


ACT = Action("a" * 32, "t", 1, 1, IMAGE, ("python", "-V"), "0" * 64)


@pytest.mark.parametrize("lost", [1, 2, 3])
def test_only_the_state_docker_reports_counts(lost):
    """Orders applied although their client failed: the process is still suspended, then resumed."""
    docker = Docker(lasts=20, orders_lost=lost)
    out = docker.sandbox().run(ACT, ".", lambda: "pause" if 5 <= docker.time < 15 else "run")
    assert (out.exit_code, out.suspended_seconds, docker.paused) == (0, 10, False)


def test_docker_silent_during_a_pause_does_not_freeze_the_process_for_good():
    """The pause is applied, but neither its client nor the reading after it answers."""
    docker, silent = Docker(lasts=20), []

    def runner(argv, **options):
        done = docker(argv, **options)
        if argv[1] == "pause":
            silent.append(1)
        if silent and len(silent) < 3 and argv[1] in ("pause", "inspect"):
            silent.append(1)
            raise subprocess.TimeoutExpired("docker", 10)
        return done

    sandbox = Sandbox(runner=runner, popen=docker.popen, clock=lambda: docker.time)
    out = sandbox.run(ACT, ".", lambda: "pause" if docker.time == 5 else "run")
    assert out.exit_code == 0 and not docker.paused and docker.lasts == 0


def test_a_process_resumed_by_someone_else_is_suspended_again():
    docker = Docker(lasts=20)

    def meddle():
        if docker.time == 10:
            docker.paused = False

    docker.hook = meddle
    out = docker.sandbox().run(ACT, ".", lambda: "pause" if 5 <= docker.time < 15 else "run")
    assert out.exit_code == 0 and len(docker.did("pause")) == 2


def test_an_output_without_end_stops_the_action():
    docker = Docker(lasts=10_000, output=b"x" * 100_000)
    out = docker.sandbox(output_limit=1000).run(ACT, ".")
    assert (out.exit_code, out.stopped, out.stdout) == (-2, "output_too_large", b"")
    assert docker.removed and docker.time < 60


def test_a_container_that_docker_still_lists_is_reported():
    docker = Docker()
    original = docker.__call__
    lists = lambda argv, **o: (
        subprocess.CompletedProcess(argv, 0, b"abc\n", b"")
        if argv[1] == "ps"
        else original(argv, **o)
    )
    out = Sandbox(runner=lists, popen=docker.popen).run(ACT, ".")
    assert out.container_left.startswith("ais-exec-") and out.exit_code == 0


def test_time_suspended_is_not_time_run_but_is_limited():
    act = Action("a" * 32, "t", 1, 1, IMAGE, ("python", "-V"), "0" * 64)
    docker = Docker(lasts=50)
    paused = docker.sandbox(timeout=60, max_suspended=40)
    done = paused.run(act, ".", lambda: "pause" if 10 <= docker.time < 45 else "run")
    assert done.exit_code == 0 and done.suspended_seconds == 35
    docker = Docker(lasts=50)
    out = docker.sandbox(timeout=60, max_suspended=40).run(act, ".", lambda: "pause")
    assert out.stopped == "suspended_too_long" and not out.timed_out and docker.removed
    docker = Docker(lasts=50)
    assert docker.sandbox(timeout=20).run(act, ".").timed_out and docker.removed
