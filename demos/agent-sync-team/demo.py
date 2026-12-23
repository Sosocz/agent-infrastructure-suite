"""Reproducible demonstration of Agent Sync as the channel of a team of coding agents (Windows).

    .venv\\Scripts\\python demos\\agent-sync-team\\demo.py

Prerequisites: the repository's virtual environment, a PostgreSQL database for the team (URL in
`.local/team-url`), PowerShell. Nothing is installed system-wide and nothing leaves the machine.

Steps:
1. Start the supervised Agent Sync service (127.0.0.1:8790, development mode off), if not running.
2. Start a short-lived development API on 127.0.0.1:8791 only to create throw-away accounts
   (email codes are returned in development mode), provision six agents, stop it.
3. Measure against the supervised service with separate OS processes: simultaneous path
   reservations, message delivery, task hand-offs, hook run time and injected context size.
4. Restart the service and kill its API process: messages, leases and live reservations must
   survive; an expired reservation must be taken over with a new epoch.
5. Write `report.json` and `report.md` in `.local/agent-sync-demo/<UTC time>/` (owner-only ACL).
Figures come from scripted processes, not language-model agents.
"""

import json
import os
import platform
import subprocess
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
SERVICE = ROOT / "integrations" / "agent_team" / "service" / "agent-sync.ps1"
ENV = os.environ | {
    "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "sdk" / "python")]),
    "PYTHONIOENCODING": "utf-8",
}


def healthy(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def step(title):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {title}", flush=True)


def run_json(*args):
    done = subprocess.run(
        [str(PYTHON), "-m", *args], cwd=ROOT, env=ENV, capture_output=True, text=True, check=True
    )
    return json.loads(done.stdout)


def main():
    out = ROOT / ".local" / "agent-sync-demo" / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out.mkdir(parents=True)
    user = os.environ.get("USERNAME", "")
    subprocess.run(
        ["icacls", str(out), "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)F", "/Q"],
        check=True,
        capture_output=True,
    )

    step("1. supervised service")
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SERVICE), "start"],
        check=True,
    )

    step("2. throw-away accounts through a development API on 127.0.0.1:8791")
    dev_env = ENV | {
        "DATABASE_URL": (ROOT / ".local" / "team-url").read_text(encoding="utf-8").strip(),
        "AIS_DEV_MODE": "1",
    }
    dev = subprocess.Popen(
        [str(PYTHON), "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1",
         "--port", "8791", "--no-access-log", "--log-level", "warning"],
        cwd=ROOT, env=dev_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        for _ in range(60):
            if healthy(8791):
                break
            time.sleep(1)
        step("3. measurements against the supervised service (several minutes)")
        bench = run_json(
            "integrations.agent_team.bench",
            "--api", "http://127.0.0.1:8790",
            "--provision-api", "http://127.0.0.1:8791",
            "--out", str(out / "team"),
            "--rounds", "50", "--messages", "40", "--handoffs", "30", "--hooks", "20",
        )  # fmt: skip
    finally:
        dev.terminate()
        dev.wait(15)

    step("4. restart and crash of the service")
    check = run_json("integrations.agent_team.service.check", "--team", str(out / "team"))

    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": {"os": platform.platform(), "python": sys.version.split()[0]},
        "bench": bench,
        "restart_and_crash": check,
    }
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out / "report.md").write_text(markdown(report), encoding="utf-8")
    step(f"5. report written to {out}")
    print(markdown(report))
    return 0 if check["all_ok"] else 1


def markdown(r):
    b, c = r["bench"], r["restart_and_crash"]
    k, m, h, x = b["conflicts"], b["messages"], b["handoffs"], b["hooks"]
    ok = "yes" if c["all_ok"] else "NO"
    return f"""# Agent Sync team channel: demonstration report

{r["date"]} - {r["machine"]["os"]}, Python {r["machine"]["python"]}. Scripted OS processes, not
language-model agents.

| Measure | Result |
|---|---|
| Simultaneous reservations of one path ({k["processes_per_round"]} processes x {k["rounds"]} rounds) | {k["reservations_granted"]} granted, {k["reservations_refused"]} refused, {k["paths_with_two_live_holders"]} paths with two holders |
| Reservation request, median | {k["reserve_request_ms_median"]} ms |
| Direct messages delivered (poll {m["poll_seconds"]} s) | {m["delivered"]}/{m["messages"]}; median {m["delivery_ms_median"]} ms, p95 {m["delivery_ms_p95"]} ms |
| Task hand-offs | {h["taken_over_with_new_epoch"]}/{h["handoffs"]} taken over with a new epoch; {h["stale_submits_refused"]} late submits refused |
| Hook run (new process), median / p95 | prompt {x["user_prompt_hook_ms_median"]} / {x["user_prompt_hook_ms_p95"]} ms; edit guard {x["pre_tool_use_guard_ms_median"]} / {x["pre_tool_use_guard_ms_p95"]} ms |
| Context added per new message (median) | {x["context_chars_per_new_message_median"]} characters |
| Restart (stop + start + healthy) | {c["restart_seconds"]} s |
| Crash of the API process to healthy again | {c["crash_recovery_seconds"]} s |
| State kept across restart and crash | {ok} |
"""


if __name__ == "__main__":
    raise SystemExit(main())
