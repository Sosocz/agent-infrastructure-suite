"""The sandbox's isolation, observed in real containers. Skipped where Docker or a local Python image is absent
(the suite itself runs inside a container without Docker): run it on a host with ``pytest tests/test_executor_docker.py``.
"""

import shutil
import subprocess

import pytest

from integrations.executor import Action, Sandbox, tree_digest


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

    def go(code, timeout=60):
        action = Action("a" * 32, "t", 1, 1, IMAGE, ("python", "-c", code), tree_digest(tmp_path))
        return Sandbox(timeout=timeout).run(action, tmp_path)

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


def test_a_timeout_kills_and_removes_the_container(run):
    out = run("import time; time.sleep(60)", timeout=5)
    assert out.timed_out
    left = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "name=ais-exec-"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert left.stdout.strip() == ""
