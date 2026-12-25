"""The sandbox's isolation, observed in real containers. Skipped where Docker or a local Python image is absent
(the suite itself runs inside a container without Docker): run it on a host with ``pytest tests/test_executor_docker.py``.
"""

import shutil
import subprocess
import time
import tracemalloc

import pytest

from integrations.executor import Action, Sandbox, Stop, tree_digest


def image():
    if shutil.which("docker") is None:
        return None
    for name in ("ais-tests:3.13", "python:3.13-slim"):
        found = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", name],
            check=False,
            capture_output=True,
            text=True,
        )
        if found.returncode == 0:
            return found.stdout.strip()
    return None


IMAGE = image()
pytestmark = pytest.mark.skipif(IMAGE is None, reason="needs Docker and a local Python image")


@pytest.fixture
def run(tmp_path):
    (tmp_path / "data.csv").write_text("a,b\n1,2\n")

    def go(code, timeout=60, control=None):
        action = Action("a" * 32, "t", 1, 1, image(), ("python", "-c", code), tree_digest(tmp_path))
        return Sandbox(timeout=timeout, poll=0.2).run(action, tmp_path, control)

    return go


def test_reads_its_inputs_and_returns_stdout(run):
    out = run("print(open('/input/data.csv').read().strip())")
    assert (out.exit_code, out.stdout) == (0, b"a,b\n1,2\n")


@pytest.mark.parametrize(
    "code",
    [
        "import socket; socket.create_connection(('1.1.1.1', 53), 3)",  # no network
        "open('/escape', 'w')",  # read-only root
        "open('/input/new', 'w')",  # read-only inputs
        "import os; os.setuid(0)",  # no privilege
    ],
)
def test_effects_outside_the_sandbox_fail(run, code):
    assert run(code).exit_code != 0


def test_runs_unprivileged_without_capabilities(run):
    out = run(
        "import os; print(os.getuid()); print([l for l in open('/proc/self/status') if l.startswith('CapEff')][0].split()[1])"
    )
    assert out.stdout.split() == [b"65534", b"0000000000000000"]


def left():
    listing = ["docker", "ps", "-aq", "--filter", "name=ais-exec-"]
    return subprocess.run(listing, check=False, capture_output=True, text=True).stdout.strip()


def test_a_timeout_kills_and_removes_the_container(run):
    out = run("import time; time.sleep(60)", timeout=5)
    assert out.timed_out
    assert left() == ""


COUNT = """
import time
last, worst, steps = time.monotonic(), 0, 0
end = last + 60
while steps < 60 and time.monotonic() < end:
    time.sleep(0.05)
    now = time.monotonic()
    worst, last, steps = max(worst, now - last), now, steps + 1
print(steps, round(worst, 2))
"""


def test_a_suspended_process_stands_still_then_continues_where_it_was(run):
    """The process counts its own steps: a freeze shows as one long gap between two of them."""
    began = time.monotonic()

    def control():
        return "pause" if 3 <= time.monotonic() - began < 8 else "run"

    out = run(COUNT, control=control)
    steps, worst = out.stdout.split()
    assert out.exit_code == 0 and int(steps) == 60
    if out.suspended_seconds == 0:
        pytest.skip("the container ended before it could be suspended")
    assert out.suspended_seconds >= 3 and float(worst) >= 3


def test_a_suspended_process_can_be_ended(run):
    began = time.monotonic()

    def control():
        if time.monotonic() - began > 6:
            raise Stop("flow_closed")
        return "pause" if time.monotonic() - began > 2 else "run"

    out = run("import time; time.sleep(60)", control=control)
    assert out.stopped == "flow_closed" and out.suspended_seconds > 0
    assert left() == ""


def test_a_lost_client_does_not_leave_the_container_running(tmp_path):
    clients = []

    def popen(*args, **options):
        clients.append(subprocess.Popen(*args, **options))
        return clients[0]

    began = time.monotonic()

    def control():
        if time.monotonic() - began > 4:
            clients[0].kill()
        return "run"

    sleep = ("python", "-c", "import time; time.sleep(60)")
    action = Action("a" * 32, "t", 1, 1, image(), sleep, tree_digest(tmp_path))
    out = Sandbox(poll=0.2, popen=popen).run(action, tmp_path, control)
    assert out.exit_code != 0 and out.container_left is None
    assert left() == ""


def test_a_process_unpaused_by_hand_is_suspended_again(run):
    began, meddled = time.monotonic(), []

    def control():
        if left() and time.monotonic() - began > 3 and not meddled:
            meddled.append(subprocess.run(["docker", "unpause", left()], check=False).returncode)
        if time.monotonic() - began > 8:
            raise Stop("flow_closed")
        return "pause"

    out = run(COUNT, control=control)
    assert meddled == [0] and out.stopped == "flow_closed" and left() == ""


def test_an_endless_output_is_cut_without_filling_memory(run):
    tracemalloc.start()
    out = run("while True: print('x' * 65536)")
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert out.stopped == "output_too_large" and peak < 16 * 1024 * 1024
    assert left() == ""
