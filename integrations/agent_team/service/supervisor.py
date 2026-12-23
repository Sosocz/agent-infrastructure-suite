"""Supervisor that keeps the local Agent Sync API running, independent of any AI session.

Started by `agent-sync.ps1 start` (or at logon by the optional scheduled task). It:
- holds a single-instance lock (`.local/agent-sync/supervisor.lock`);
- makes sure PostgreSQL answers (runs `.local/pg.py start` when it does not);
- applies migrations, then runs Uvicorn on 127.0.0.1 only, without proxy headers, AIS_DEV_MODE=0;
- checks /v1/health every 10 s; a dead process or 3 failed checks in a row means a restart, with
  exponential back-off (1 s to 60 s, reset after 5 minutes of health);
- writes `status.json` and logs (`supervisor.log`, `api.log`, rotated at 5 MB);
- stops cleanly when `stop.request` appears.
The database URL is read from a file (default `.local/team-url`) and passed to the API process
environment only; it is never written to a log or to status.json.
"""

import json
import msvcrt
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STATE = ROOT / ".local" / "agent-sync"
CONFIG = STATE / "service.json"
DEFAULTS = {
    "host": "127.0.0.1",
    "port": 8790,
    "database_url_file": ".local/team-url",
    "postgres_start": [".venv/Scripts/python.exe", ".local/pg.py", "start"],
    "health_seconds": 10,
    "failures_before_restart": 3,
}
NO_WINDOW = 0x08000000
NEW_GROUP = 0x00000200
MAX_LOG = 5 * 1024**2
CHILD = []  # the running API process, also seen by the error handler of main()


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def log(message):
    path = STATE / "supervisor.log"
    rotate(path)
    with open(path, "a", encoding="utf-8") as out:
        out.write(f"{now()} {message}\n")


def rotate(path):
    if path.exists() and path.stat().st_size > MAX_LOG:
        os.replace(path, path.with_suffix(path.suffix + ".1"))


def write_status(**fields):
    tmp = STATE / "status.tmp"
    tmp.write_text(json.dumps(fields, indent=1), encoding="utf-8")
    os.replace(tmp, STATE / "status.json")


def settings():
    cfg = dict(DEFAULTS)
    if CONFIG.exists():
        cfg.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    if cfg["host"] not in ("127.0.0.1", "::1"):
        raise SystemExit("Agent Sync listens on the loopback interface only")
    return cfg


def database_url(cfg):
    return (ROOT / cfg["database_url_file"]).read_text(encoding="utf-8").strip()


def port_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def ensure_postgres(cfg, url):
    from sqlalchemy.engine import make_url

    target = make_url(url)
    host, port = target.host or "127.0.0.1", target.port or 5432
    if port_open(host, port):
        return True
    command = [str(ROOT / part) if i < 2 else part for i, part in enumerate(cfg["postgres_start"])]
    if not Path(command[1]).exists():
        log("postgres not reachable and no start command available")
        return False
    log("postgres not reachable: starting it")
    result = subprocess.run(
        command, check=False, cwd=ROOT, capture_output=True, creationflags=NO_WINDOW, timeout=120
    )
    log(f"postgres start exit {result.returncode}")
    return port_open(host, port)


def healthy(cfg):
    try:
        host = "[::1]" if cfg["host"] == "::1" else cfg["host"]
        url = f"http://{host}:{cfg['port']}/v1/health"
        with urllib.request.urlopen(url, timeout=3) as response:
            return response.status == 200
    except OSError:
        return False


def child_env(url):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("AIS_", "DATABASE_URL", "TEST_DATABASE_URL"))
    }
    env.update(
        DATABASE_URL=url,
        AIS_DEV_MODE="0",
        PYTHONPATH=os.pathsep.join([str(ROOT), str(ROOT / "sdk" / "python")]),
        PYTHONUNBUFFERED="1",
        PYTHONIOENCODING="utf-8",
    )
    return env


def migrate(env):
    python = str(ROOT / ".venv" / "Scripts" / "python.exe")
    result = subprocess.run(
        [python, "-m", "alembic", "upgrade", "head"],
        check=False,
        cwd=ROOT,
        env=env,
        capture_output=True,
        creationflags=NO_WINDOW,
        timeout=300,
    )
    if result.returncode:
        log(f"migration failed with exit code {result.returncode}")
    return result.returncode == 0


def start_api(cfg, env):
    rotate(STATE / "api.log")
    python = str(ROOT / ".venv" / "Scripts" / "python.exe")
    output = open(STATE / "api.log", "ab")  # noqa: SIM115 - handed to the child
    proc = subprocess.Popen(
        [
            python, "-m", "uvicorn", "backend.main:app",
            "--host", cfg["host"], "--port", str(cfg["port"]),
            "--no-proxy-headers", "--no-access-log", "--log-level", "warning",
        ],
        cwd=ROOT,
        env=env,
        stdout=output,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=NO_WINDOW | NEW_GROUP,
    )  # fmt: skip
    CHILD[:] = [proc]
    return proc


def stop_api(proc):
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.send_signal(signal.CTRL_BREAK_EVENT)
        proc.wait(10)
    except (OSError, subprocess.TimeoutExpired):
        proc.kill()
        proc.wait(10)


def main():
    STATE.mkdir(parents=True, exist_ok=True)
    lock = open(STATE / "supervisor.lock", "a+")  # noqa: SIM115 - held for the process lifetime
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return 0  # another supervisor already runs: nothing to do, not a failure
    while True:
        try:
            return serve()
        except Exception as exc:  # noqa: BLE001 - the supervisor itself must not die
            log(f"supervisor error {type(exc).__name__}, resuming in 5 s")
            for proc in CHILD:
                stop_api(proc)
            time.sleep(5)


def start_agent_supervisor(cfg):
    """Optionally restart the Agent Supervisor watchdog at Windows logon."""
    configured = cfg.get("agent_supervisor_config")
    if not configured:
        return
    config_path = (ROOT / configured).resolve()
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "sdk" / "python")
    subprocess.Popen(
        [
            sys.executable,
            "-m",
            "integrations.agent_supervisor",
            "watch",
            "--config",
            str(config_path),
        ],
        cwd=ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=NO_WINDOW | 0x00000008,
    )


def serve():
    stop_file = STATE / "stop.request"
    stop_file.unlink(missing_ok=True)
    cfg = settings()
    start_agent_supervisor(cfg)
    url = database_url(cfg)
    env = child_env(url)
    started, restarts, backoff = now(), 0, 1
    proc, proc_started, failures, last_health = None, None, 0, None
    log(f"supervisor {os.getpid()} started on {cfg['host']}:{cfg['port']}")
    while not stop_file.exists():
        if proc is None or proc.poll() is not None:
            if proc is not None:
                restarts += 1
                log(f"api exited with {proc.returncode}; restart #{restarts} in {backoff}s")
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)
            if ensure_postgres(cfg, url) and migrate(env):
                proc, proc_started, failures = start_api(cfg, env), time.time(), 0
                log(f"api {proc.pid} started")
            else:
                proc = None
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)
        else:
            ok = healthy(cfg)
            if ok:
                failures, last_health = 0, now()
                if time.time() - proc_started > 300:
                    backoff = 1
            elif time.time() - proc_started > 20:
                failures += 1
                if failures >= cfg["failures_before_restart"]:
                    log(f"api {proc.pid} unhealthy {failures} times: restarting")
                    stop_api(proc)
        write_status(
            supervisor_pid=os.getpid(),
            api_pid=proc.pid if proc and proc.poll() is None else None,
            host=cfg["host"],
            port=cfg["port"],
            started_at=started,
            restarts=restarts,
            last_healthy_at=last_health,
            updated_at=now(),
        )
        for _ in range(cfg["health_seconds"]):
            if stop_file.exists():
                break
            if proc is not None and proc.poll() is not None:
                break
            time.sleep(1)
    log("stop requested")
    stop_api(proc)
    stop_file.unlink(missing_ok=True)
    write_status(supervisor_pid=None, api_pid=None, stopped_at=now(), restarts=restarts)
    log("supervisor stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
