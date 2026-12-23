"""Check that the supervised Agent Sync keeps the team's state across a restart and a crash.

    python -m integrations.agent_team.service.check --team .local/agent-team-bench

Uses a throw-away team (from `bench`: a1 manager, a2..a6 agents), never the real one. Steps:
1. a2 sends a direct message to a3, claims a task, reserves P for 3 s; a3 reserves Q for 1 h.
2. `agent-sync.ps1 restart`, timed.
3. After the restart: the message is still unread for a3, a2 still holds the task under the same
   epoch (heartbeat accepted), Q is still refused to a2, P has expired and a3 takes it (epoch + 1).
4. The API process is killed (taskkill /F); time until the supervisor has it healthy again.
5. After the crash: same checks, and a2 can submit its result.
"""

import argparse
import json
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

from integrations.agent_team.team import Team, TeamError

ROOT = Path(__file__).resolve().parents[3]
STATE = ROOT / ".local" / "agent-sync"
SCRIPT = Path(__file__).with_name("agent-sync.ps1")


def ps(command):
    started = time.time()
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), command],
        check=True,
        capture_output=True,
    )
    return round(time.time() - started, 2)


def healthy(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def teams(folder):
    return {n: Team(Path(folder) / f"{n}.json") for n in ("a1", "a2", "a3")}


def verify(folder, marker, task, epoch, q):
    t = teams(folder)
    out = {}
    out["message_still_unread"] = any(m["text"] == marker for m in t["a3"].inbox()["messages"])
    status = t["a2"].client().sync_task_status(t["a2"].workspace, task)
    out["task_same_owner_and_epoch"] = status["owner"] == t["a2"].me and status["epoch"] == epoch
    t["a2"].heartbeat(task, minutes=60)
    out["heartbeat_accepted"] = True
    try:
        t["a2"].reserve([q], minutes=1)
        out["live_reservation_kept"] = False
    except TeamError:
        out["live_reservation_kept"] = True
    return out, t


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--team", default=".local/agent-team-bench")
    cli.add_argument("--port", type=int, default=8790)
    args = cli.parse_args()
    run = uuid.uuid4().hex[:6]
    t = teams(args.team)
    marker, task = f"persist-{run}", f"persist-{run}"
    p, q = f"check/{run}/P.py", f"check/{run}/Q.py"
    t["a2"].send(marker, to="a3", journal=False)
    t["a1"].add_task(task, "restart check")
    epoch = t["a2"].claim(task, minutes=60)["epoch"]
    first = t["a2"].reserve([p], minutes=0.05)["held"][0]["epoch"]  # 3 s
    t["a3"].reserve([q], minutes=60)
    report = {"restart_seconds": ps("restart")}
    after, t = verify(args.team, marker, task, epoch, q)
    time.sleep(max(0, 3.5 - report["restart_seconds"]))
    taken = t["a3"].reserve([p], minutes=1)["held"][0]["epoch"]
    after["expired_reservation_taken_with_new_epoch"] = taken == first + 1
    report["after_restart"] = after

    status = json.loads((STATE / "status.json").read_text(encoding="utf-8"))
    before = status["restarts"]
    subprocess.run(
        ["taskkill", "/F", "/PID", str(status["api_pid"])], check=True, capture_output=True
    )
    killed = time.time()
    while healthy(args.port):
        time.sleep(0.1)
    while not healthy(args.port):
        if time.time() - killed > 120:
            raise SystemExit("API not back after 120 s")
        time.sleep(0.2)
    report["crash_recovery_seconds"] = round(time.time() - killed, 2)
    time.sleep(1)
    status = json.loads((STATE / "status.json").read_text(encoding="utf-8"))
    report["supervisor_counted_restart"] = status["restarts"] == before + 1
    after, t = verify(args.team, marker, task, epoch, q)
    t["a2"].submit(task, "checked")
    after["submit_after_crash"] = True
    report["after_crash"] = after
    report["all_ok"] = (
        all(v for part in (report["after_restart"], report["after_crash"]) for v in part.values())
        and report["supervisor_counted_restart"]
    )
    (STATE / "check-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
