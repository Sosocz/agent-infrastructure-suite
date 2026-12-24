"""Run one agent action at the point of effect, under three independent controls.

1. Sync fencing: the action names the claim's epoch. The executor extends the lease with that epoch before
   anything happens; once another agent has claimed the task, the stale epoch is refused and nothing runs.
2. Autonomy permit: the executor redeems the permit for the SHA-256 of these exact action bytes, once,
   immediately before the effect (``Autonomy.execute``). Other bytes, an expired, reused or demoted permit:
   nothing runs. It then runs the bytes it redeemed, never a copy kept elsewhere.
3. Docker sandbox: no network, read-only root file system, every Linux capability dropped, no privilege
   escalation, an unprivileged user, process, memory and CPU limits, a wall-clock timeout, and the inputs
   mounted read-only. The image is pinned by digest. Without Docker the executor refuses: it never runs an
   action on the host.

The result's digest is submitted to Sync with the same epoch. The outcome is not the executor's to judge:
the Autonomy observer key records it, with the result digest as evidence.

Not covered: kernel-level escapes from Docker itself (use gVisor or a microVM runtime with ``runtime=``),
effects on external systems (the sandbox has no network by design), and actions longer than the lease.
"""

import json
import re
import shutil
import subprocess
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any

from ais_client import APIError, Client

IMAGE = re.compile(r"^(sha256:[0-9a-f]{64}|[a-z0-9][a-z0-9._/:-]{0,200}@sha256:[0-9a-f]{64})$")
NAME = re.compile(r"^[A-Za-z0-9_-]{1,96}$")
KEY = re.compile(r"^[a-f0-9]{32}$")


class Refused(Exception):
    """The action did not run. ``code`` says which control refused it."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Action:
    workspace: str
    task: str
    revision: int
    epoch: int
    image: str
    argv: tuple[str, ...]
    input_sha256: str

    def __post_init__(self):
        if not (KEY.fullmatch(self.workspace) and NAME.fullmatch(self.task)):
            raise ValueError("invalid workspace or task")
        if not IMAGE.fullmatch(self.image):
            raise ValueError("the image must be pinned by digest")
        if not self.argv or not all(isinstance(a, str) and "\x00" not in a for a in self.argv):
            raise ValueError("argv must be a non-empty list of strings")
        if not (
            self.revision > 0 and self.epoch > 0 and re.fullmatch("[0-9a-f]{64}", self.input_sha256)
        ):
            raise ValueError("invalid revision, epoch or input digest")

    def encode(self) -> bytes:
        """The canonical bytes the permit authorizes."""
        body = {k: list(v) if isinstance(v, tuple) else v for k, v in self.__dict__.items()}
        return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()

    @classmethod
    def decode(cls, payload: bytes) -> "Action":
        body = json.loads(payload)
        return cls(**body | {"argv": tuple(body["argv"])})

    def digest(self) -> str:
        return sha256(self.encode()).hexdigest()


def tree_digest(folder: Path) -> str:
    """Digest of a folder's files and their relative paths, independent of the platform."""
    root = Path(folder)
    entries = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        if path.is_symlink():
            raise ValueError("inputs may not contain symbolic links")
        entries.append([path.relative_to(root).as_posix(), sha256(path.read_bytes()).hexdigest()])
    return sha256(json.dumps(entries, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Outcome:
    exit_code: int
    stdout: bytes
    timed_out: bool

    @property
    def sha256(self) -> str:
        return sha256(self.stdout).hexdigest()


@dataclass
class Sandbox:
    """``docker run`` with every isolation flag; one container per action, removed afterwards."""

    docker: str = "docker"
    memory: str = "256m"
    cpus: str = "1"
    pids: int = 64
    timeout: int = 60
    output_limit: int = 4 * 1024 * 1024
    runtime: str | None = None
    runner: Callable[..., Any] = field(default=subprocess.run, repr=False)

    def available(self) -> bool:
        if shutil.which(self.docker) is None:
            return False
        probe = self.runner(
            [self.docker, "version", "--format", "{{.Server.Version}}"],
            capture_output=True,
            timeout=15,
        )
        return probe.returncode == 0

    def command(self, action: Action, inputs: Path, name: str) -> list[str]:
        return [
            self.docker,
            "run",
            "--rm",
            "--name",
            name,
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            "65534:65534",
            "--pids-limit",
            str(self.pids),
            "--memory",
            self.memory,
            "--memory-swap",
            self.memory,
            "--cpus",
            self.cpus,
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=16m",
            "--mount",
            f"type=bind,source={Path(inputs).resolve()},target=/input,readonly",
            "--workdir",
            "/input",
            "--entrypoint",
            action.argv[0],
            *(["--runtime", self.runtime] if self.runtime else []),
            action.image,
            *action.argv[1:],
        ]

    def run(self, action: Action, inputs: Path) -> Outcome:
        name = "ais-exec-" + uuid.uuid4().hex[:16]
        try:
            done = self.runner(
                self.command(action, inputs, name), capture_output=True, timeout=self.timeout
            )
        except subprocess.TimeoutExpired:
            self.runner([self.docker, "kill", name], capture_output=True, timeout=30)
            return Outcome(exit_code=-1, stdout=b"", timed_out=True)
        if len(done.stdout) > self.output_limit:
            return Outcome(exit_code=-2, stdout=b"", timed_out=False)
        return Outcome(exit_code=done.returncode, stdout=done.stdout, timed_out=False)


@dataclass(frozen=True)
class Report:
    action_sha256: str
    permit: dict
    outcome: Outcome
    submitted: dict | None
    refused: str | None = None


class Executor:
    """Holds the agent's Sync key and the manager key that redeems permits; never the observer's key."""

    def __init__(self, agent: Client, redeemer: Client, sandbox: Sandbox):
        self.agent, self.redeemer, self.sandbox = agent, redeemer, sandbox

    def _sync(self, op: str, action: Action, **fields) -> dict:
        body = {
            "op": op,
            "request_id": "exec-" + uuid.uuid4().hex,
            "workspace": action.workspace,
            "task": action.task,
            "revision": action.revision,
            "epoch": action.epoch,
        } | fields
        return self.agent._call("POST", "sync", body)

    def run(self, autonomy: str, permit: str, action: Action, inputs: Path) -> Report:
        if not self.sandbox.available():
            raise Refused("sandbox_unavailable")
        if tree_digest(inputs) != action.input_sha256:
            raise Refused("input_mismatch")
        try:  # Fencing first: a stale claim must not consume the permit.
            self._sync("heartbeat", action, lease_seconds=self.sandbox.timeout + 120)
        except APIError as error:
            raise Refused(error.code) from error
        ran: list[Outcome] = []

        def effect(payload: bytes) -> Outcome:
            ran.append(self.sandbox.run(Action.decode(payload), inputs))
            return ran[0]

        try:
            outcome = self.redeemer.autonomy.execute(autonomy, permit, action.encode(), effect)
        except APIError as error:
            raise Refused(error.code) from error
        receipt = {"id": permit, "state": "redeemed", "action_sha256": action.digest()}
        if outcome.timed_out or outcome.exit_code != 0:
            return Report(action.digest(), receipt, outcome, None, "action_failed")
        try:
            submitted = self._sync("submit_result", action, result_sha256=outcome.sha256)
        except APIError as error:  # The effect happened; its result is fenced out and says so.
            return Report(action.digest(), receipt, outcome, None, error.code)
        return Report(action.digest(), receipt, outcome, submitted)
