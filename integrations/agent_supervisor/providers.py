"""Local process adapters. Provider output is consumed as JSONL and never logged."""

import json
import os
import queue
import signal
import subprocess
import threading
import time
from pathlib import Path
from uuid import UUID


def session_id(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None


def command(agent, session):
    executable = str(Path(agent["executable"]).resolve(strict=True))
    provider = agent["provider"]
    if provider == "sim":
        return [executable, str(Path(agent["fixture"]).resolve(strict=True))]
    if provider == "claude":
        args = [
            executable,
            "--print",
            "--verbose",
            "--output-format",
            "stream-json",
            "--max-turns",
            str(agent["max_turns"]),
        ]
        return args + (["--resume", session] if session else [])
    args = [executable, "exec"]
    if session:
        args += ["resume", "--json", session]
    else:
        args += ["--json"]
    if agent.get("model"):
        args += ["--model", agent["model"]]
    if agent.get("reasoning_effort"):
        args += ["-c", "model_reasoning_effort=" + json.dumps(agent["reasoning_effort"])]
    return args + ["-"]


def child_env(agent):
    allowed = {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "COMSPEC",
        "PATHEXT",
        "HOMEDRIVE",
        "HOMEPATH",
        "HOME",
        "LANG",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    if agent["provider"] != "sim":
        key = "CLAUDE_CONFIG_DIR" if agent["provider"] == "claude" else "CODEX_HOME"
        env[key] = str(Path(agent["profile"]).resolve(strict=True))
    return env


def events(event, outcome):
    candidate = session_id(event.get("session_id") or event.get("thread_id"))
    if candidate:
        outcome["session"] = candidate
    info = event.get("rate_limit_info")
    if (
        event.get("type") == "rate_limit_event"
        and isinstance(info, dict)
        and info.get("status") == "rejected"
    ):
        outcome["limited"] = True
        stamp = info.get("resetsAt")
        if type(stamp) in (float, int) and time.time() < stamp < time.time() + 90 * 86400:
            outcome["reset_at"] = stamp
    error = event.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    if isinstance(code, str) and code in {
        "rate_limit_exceeded",
        "usage_limit_reached",
        "insufficient_quota",
    }:
        outcome["limited"] = True
    if (
        event.get("type") in {"error", "turn.failed"}
        and "limit" in str(event.get("message", "")).lower()
    ):
        outcome["limited"] = True
    if event.get("type") in {"turn.completed", "result"}:
        usage = event.get("usage")
        if isinstance(usage, dict):
            keys = (
                "input_tokens",
                "output_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
            )
            values = [usage.get(k, 0) for k in keys]
            if any(k in usage for k in keys) and all(type(v) is int and v >= 0 for v in values):
                outcome["tokens"] = outcome.get("tokens", 0) + sum(values)
        if event.get("is_error") or str(event.get("subtype", "")).startswith("error"):
            outcome["error"] = True


def terminate(proc):
    if proc.poll() is not None:
        return False
    if os.name == "nt":
        result = subprocess.run(
            ["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
        if result.returncode:
            return False
    else:
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait(timeout=10)
    return True


def run(agent, cwd, prompt, prior_session, cancel, checkpoint, token_budget):
    proc = subprocess.Popen(
        command(agent, prior_session),
        cwd=cwd,
        env=child_env(agent),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=os.name != "nt",
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    outcome = {"session": prior_session, "limited": False}
    lines = queue.Queue(256)

    def read():
        try:
            while line := proc.stdout.readline(1024 * 1024):
                lines.put(line)
        finally:
            lines.put(None)

    threading.Thread(target=read, daemon=True).start()
    deadline = time.monotonic() + agent["seconds"]
    try:
        try:
            proc.stdin.write(prompt.encode("utf-8"))
            proc.stdin.close()
        except BrokenPipeError:
            pass
        while True:
            if (
                cancel.is_set()
                or time.monotonic() >= deadline
                or outcome.get("tokens", 0) >= token_budget
            ):
                checkpoint(outcome)
                outcome["uncertain"] = not terminate(proc)
                outcome["interrupted"] = True
                break
            try:
                line = lines.get(timeout=0.1)
            except queue.Empty:
                continue
            if line is None:
                break
            try:
                event = json.loads(line)
            except (UnicodeError, ValueError):
                continue
            if isinstance(event, dict):
                before = outcome.copy()
                events(event, outcome)
                if outcome != before:
                    checkpoint(outcome)
        outcome["exit"] = proc.wait(timeout=5)
        return outcome
    except BaseException:
        terminate(proc)
        raise
    finally:
        proc.stdout.close()
