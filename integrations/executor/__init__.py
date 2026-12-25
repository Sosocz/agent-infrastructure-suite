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

While the action runs, the executor supervises it: it keeps extending the lease, and stops the container
when the claim is lost or can no longer be confirmed before the lease ends. A ``control`` can also suspend the
running process and resume it where it was: ``FlowControl`` does so from the state of an AIS flow, so
that a preempted or suspended flow freezes the real process and a cancelled one ends it.

The result's digest is submitted to Sync with the same epoch. The outcome is not the executor's to judge:
the Autonomy observer key records it, with the result digest as evidence.

Not covered: kernel-level escapes from Docker itself (use gVisor or a microVM runtime with ``runtime=``),
effects on external systems (the sandbox has no network by design), moving a process to another machine, and
an executor that is killed: its container stays until someone removes it (``integrations.inventory`` lists it
when it carries labels).
"""

import json
import re
import shutil
import subprocess
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from threading import Thread
from typing import Any, Literal

import httpx
from ais_client import APIError, Client

IMAGE = re.compile(r"^(sha256:[0-9a-f]{64}|[a-z0-9][a-z0-9._/:-]{0,200}@sha256:[0-9a-f]{64})$")
NAME = re.compile(r"^[A-Za-z0-9_-]{1,96}$")
KEY = re.compile(r"^[a-f0-9]{32}$")
LABEL = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
Wanted = Literal["run", "pause"]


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


class Stop(Exception):
    """Raised by a control to end the running action. ``code`` says why."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Outcome:
    exit_code: int
    stdout: bytes
    timed_out: bool
    stopped: str | None = None
    suspended_seconds: float = 0.0
    container_left: str | None = None  # its name, when Docker did not confirm that it is gone

    @property
    def sha256(self) -> str:
        return sha256(self.stdout).hexdigest()


@dataclass
class Sandbox:
    """``docker run`` with every isolation flag; one container per action, removed afterwards.

    ``timeout`` counts the time the process may run, not the time it is suspended, which ``max_suspended``
    limits. ``labels`` are written on the container, for example the reservation it belongs to.
    """

    docker: str = "docker"
    memory: str = "256m"
    cpus: str = "1"
    pids: int = 64
    timeout: float = 60
    max_suspended: float = 3600
    output_limit: int = 4 * 1024 * 1024
    runtime: str | None = None
    labels: dict[str, str] = field(default_factory=dict)
    poll: float = 0.5
    runner: Callable[..., Any] = field(default=subprocess.run, repr=False)
    popen: Callable[..., Any] = field(default=subprocess.Popen, repr=False)
    clock: Callable[[], float] = field(default=time.monotonic, repr=False)

    def __post_init__(self):
        for key, value in self.labels.items():
            if not LABEL.fullmatch(key) or not value.isprintable():
                raise ValueError("invalid label")

    def available(self) -> bool:
        return shutil.which(self.docker) is not None and bool(
            self._ask("version", "--format", "{{.Server.Version}}")
        )

    def _ask(self, *args: str) -> str | None:
        """What Docker prints, or None when it refuses or does not answer in time."""
        try:
            done = self.runner([self.docker, *args], capture_output=True, timeout=10)
        except subprocess.TimeoutExpired:
            return None
        return None if done.returncode else done.stdout.decode("utf-8", "replace").strip()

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
            "--log-driver",
            "none",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=16m",
            "--mount",
            f"type=bind,source={Path(inputs).resolve()},target=/input,readonly",
            "--workdir",
            "/input",
            "--entrypoint",
            action.argv[0],
            *(x for k, v in sorted(self.labels.items()) for x in ("--label", f"{k}={v}")),
            *(["--runtime", self.runtime] if self.runtime else []),
            action.image,
            *action.argv[1:],
        ]

    def run(
        self, action: Action, inputs: Path, control: Callable[[], Wanted] | None = None
    ) -> Outcome:
        """Run to the end, asking ``control`` at every poll whether the process should run or be suspended."""
        name = "ais-exec-" + uuid.uuid4().hex[:16]
        process = self.popen(
            self.command(action, inputs, name),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        output = bytearray()
        reader = Thread(
            target=_collect, args=(process.stdout, self.output_limit, output), daemon=True
        )
        reader.start()
        running = suspended = 0.0
        paused, last, stopped = False, self.clock(), None
        try:
            while not _ended(process, self.poll):
                at = self.clock()
                if paused:
                    suspended += at - last
                else:
                    running += at - last
                last = at
                if len(output) > self.output_limit:
                    break
                if running >= self.timeout:
                    raise Stop("timeout")
                if suspended >= self.max_suspended:
                    raise Stop("suspended_too_long")
                paused = self._steer(name, control() if control else "run", paused)
        except Stop as stop:
            stopped = stop.code
        finally:
            gone = self._remove(process, name)
        reader.join(timeout=10)
        left = None if gone else name
        if stopped:
            return Outcome(-1, b"", stopped == "timeout", stopped, suspended, left)
        if len(output) > self.output_limit:
            return Outcome(-2, b"", False, "output_too_large", suspended, left)
        return Outcome(process.returncode, bytes(output), False, None, suspended, left)

    def _steer(self, name: str, wanted: Wanted, paused: bool) -> bool:
        """Bring the container to the wanted state and return the state Docker reports.

        An order can fail, be late, or be undone by someone else: only the reported state counts, and the order
        is given again at the next poll as long as they differ.
        """
        if wanted == "run" and not paused:
            return False
        for order in (True, False):
            state = self._ask("inspect", "--format", "{{.State.Paused}}", name)
            paused = paused if state is None else state == "true"
            if paused == (wanted == "pause") or not order:
                break
            self._ask("pause" if wanted == "pause" else "unpause", name)
            paused = True  # until Docker says otherwise: a later order to run must then look again
        return paused

    def _remove(self, process: Any, name: str) -> bool:
        """Remove the container, also after its client ended: a client can die and leave it running.

        While the client lives, it may still be creating the container, so it must end first.
        """
        for _ in range(20):
            self._ask("rm", "--force", name)
            if _ended(process, 1):
                break
        else:
            process.kill()
            process.wait()
        for _ in range(20):
            if self._ask("ps", "--all", "--quiet", "--filter", f"name=^/?{name}$") == "":
                return True
            self._ask("rm", "--force", name)
            time.sleep(0.1)
        return False


def _ended(process: Any, timeout: float) -> bool:
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        return False
    return True


def _collect(stream: Any, limit: int, output: bytearray) -> None:
    """Keep one byte more than the limit, and drain the rest so that the process is never blocked."""
    while chunk := stream.read1(65536):
        output += chunk[: limit + 1 - len(output)]


class FlowControl:
    """Suspend, resume or stop the process as the AIS flow it works for is suspended, resumed or closed.

    The flow's holder must stay the one that started the action: once an heir has resumed the flow, this process
    no longer speaks for it and is stopped, even if the flow has come back to the first holder since.
    """

    def __init__(self, reader: Client, tree: str, flow: str):
        self.reader, self.tree, self.flow = reader, tree, flow
        state = self._state()
        self.holder, self.epoch = state["holder"], state["epoch"]
        if state["status"] != "running" or self.holder is None:
            raise Refused("flow_not_running")

    def _state(self) -> dict:
        found = self.reader.flow_tree(self.tree)["flows"].get(self.flow)
        if found is None:
            raise Refused("flow_not_found")
        return found

    def __call__(self) -> Wanted:
        state = self._state()
        since = (e["holder"] for e in state["lineage"] if e["epoch"] > self.epoch)
        if any(holder != self.holder for holder in since):
            raise Stop("flow_taken_over")
        if state["status"] == "suspended":
            return "pause"
        if state["status"] != "running":
            raise Stop("flow_closed")
        return "run"


@dataclass(frozen=True)
class Report:
    action_sha256: str
    permit: dict
    outcome: Outcome
    submitted: dict | None
    refused: str | None = None


def _passing(error: Exception) -> bool:
    """A failure that a later attempt can overcome, as opposed to an answer of AIS."""
    return not isinstance(error, APIError) or error.status >= 500 or error.status == 429


class _Supervision:
    """Renews the lease and reads the control while the action runs. Called at each poll of the sandbox.

    The requests run in another thread (``submit``), one at a time: a server that does not answer cannot delay
    the end of a process whose lease is over. ``held`` is when the last accepted renewal was sent: the lease ends
    no earlier than that plus its length.
    """

    def __init__(self, beat, control, seconds: float, held: float, clock, submit):
        self.beat, self.control, self.seconds, self.clock = beat, control, seconds, clock
        self.held = self.tried = self.read = held
        self.submit, self.pending, self.wanted = submit, None, "run"

    def __call__(self) -> Wanted:
        at = self.clock()
        self._collect()
        if self.pending is None:
            # Every third of the lease, then every 2 s after a failure.
            beat = at - self.tried >= (self.seconds / 3 if self.held == self.tried else 2)
            look = self.control is not None and at - self.read >= 1
            if beat or look:
                self.tried, self.read = at if beat else self.tried, at if look else self.read
                self.pending: Future | None = self.submit(self._ask, beat, look)
                self._collect()
        if at - self.held >= self.seconds:
            raise Stop("lease_unconfirmed")
        return self.wanted

    def _collect(self) -> None:
        if self.pending is not None and self.pending.done():
            renewed, wanted = self.pending.result()
            self.pending = None
            self.held = self.tried if renewed else self.held
            self.wanted = wanted or self.wanted  # the last known order stands

    def _ask(self, beat: bool, look: bool) -> tuple[bool, Wanted | None]:
        return bool(beat and self._answer(self.beat)), self._answer(self.control) if look else None

    @staticmethod
    def _answer(call: Callable[[], Any]) -> Any:
        try:
            return call()
        except (APIError, Refused, httpx.HTTPError) as error:
            if isinstance(error, Refused) or not _passing(error):
                raise Stop(error.code) from error
            return None


class Executor:
    """Holds the agent's Sync key and the manager key that redeems permits; never the observer's key.

    ``lease_seconds`` is how long the process may outlive the last confirmation that the claim is current. Its
    result is fenced by the server in any case.
    """

    def __init__(
        self,
        agent: Client,
        redeemer: Client,
        sandbox: Sandbox,
        lease_seconds: int = 60,
        submit: Callable[..., Future] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not 5 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 5 and 3600")
        self.agent, self.redeemer, self.sandbox = agent, redeemer, sandbox
        self.lease_seconds, self.submit, self.sleep = lease_seconds, submit, sleep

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

    def _heartbeat(self, action: Action) -> dict:
        return self._sync("heartbeat", action, lease_seconds=self.lease_seconds)

    def _deliver(
        self, action: Action, outcome: Outcome, until: float
    ) -> tuple[dict | None, str | None]:
        """Submit the result, again after a passing failure: the same request gets the same receipt."""
        fields = {"request_id": "exec-" + uuid.uuid4().hex, "result_sha256": outcome.sha256}
        while True:
            try:
                return self._sync("submit_result", action, **fields), None
            except (APIError, httpx.HTTPError) as error:
                if not _passing(error):
                    return None, error.code  # the effect happened; its result is fenced out
            if self.sandbox.clock() >= until:
                return None, "result_unconfirmed"
            self.sleep(1)

    def run(
        self,
        autonomy: str,
        permit: str,
        action: Action,
        inputs: Path,
        control: Callable[[], Wanted] | None = None,
    ) -> Report:
        if not self.sandbox.available():
            raise Refused("sandbox_unavailable")
        if tree_digest(inputs) != action.input_sha256:
            raise Refused("input_mismatch")
        asked = self.sandbox.clock()
        try:  # Fencing first: a stale claim must not consume the permit.
            claim = self._heartbeat(action)
        except APIError as error:
            raise Refused(error.code) from error
        except httpx.HTTPError as error:
            raise Refused("unreachable") from error
        if isinstance(control, FlowControl) and control.holder != claim["owner"]:
            raise Refused("flow_taken_over")
        if control:  # The flow may have changed since the control was made.
            try:
                if control() == "pause":
                    raise Refused("flow_not_running")
            except (Stop, APIError) as error:
                raise Refused(error.code) from error
            except httpx.HTTPError as error:
                raise Refused("unreachable") from error
        pool = ThreadPoolExecutor(1) if self.submit is None else None
        watch = _Supervision(
            lambda: self._heartbeat(action),
            control,
            self.lease_seconds,
            asked,
            self.sandbox.clock,
            self.submit or pool.submit,
        )

        def effect(payload: bytes) -> Outcome:
            return self.sandbox.run(Action.decode(payload), inputs, watch)

        try:
            outcome = self.redeemer.autonomy.execute(autonomy, permit, action.encode(), effect)
        except APIError as error:
            raise Refused(error.code) from error
        except httpx.HTTPError as error:  # Nothing ran, but the permit may be spent.
            raise Refused("redemption_unconfirmed") from error
        finally:
            if pool:
                pool.shutdown(wait=False, cancel_futures=True)
        receipt = {"id": permit, "state": "redeemed", "action_sha256": action.digest()}
        if outcome.exit_code != 0:
            refused = "action_failed" if outcome.timed_out else outcome.stopped or "action_failed"
            return Report(action.digest(), receipt, outcome, None, refused)
        submitted, refused = self._deliver(action, outcome, watch.held + self.lease_seconds)
        return Report(action.digest(), receipt, outcome, submitted, refused)
