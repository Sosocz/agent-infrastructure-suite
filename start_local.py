"""Start the whole of AIS on this computer: PostgreSQL 17, API, portal and a demo organization.

    uv run --locked --no-dev --extra topology python start_local.py

Needs uv and Node.js 24. The first start downloads the locked dependencies and builds the portal; later
starts reuse them. Everything listens on 127.0.0.1 and lives in `.local/`, next to this file. Ctrl+C
stops it and keeps the data. This is a local evaluation setup with development tokens and simulated
payments, not a production deployment.

Ports: AIS_PORTAL_WEB_PORT (3000), AIS_PORTAL_API_PORT (8010), AIS_LOCAL_PG_PORT (55432).
"""

import os
import platform
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parent
STATE = ROOT / ".local"
PORT = os.getenv("AIS_LOCAL_PG_PORT", "55432")
POSTGRES = "17.12.0-beta.19"
PACKAGES = {
    ("Windows", "AMD64"): "windows-x64",
    ("Linux", "x86_64"): "linux-x64",
    ("Linux", "aarch64"): "linux-arm64",
    ("Darwin", "arm64"): "darwin-arm64",
    ("Darwin", "x86_64"): "darwin-x64",
}


def run(*command):
    subprocess.run([str(c) for c in command], cwd=ROOT, check=True)


def secret(name):
    path = STATE / name
    if not path.exists():
        path.touch(mode=0o600)
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path


def programs(npm):
    try:
        package = "@embedded-postgres/" + PACKAGES[platform.system(), platform.machine()]
    except KeyError:
        raise SystemExit("No bundled PostgreSQL for this system. Use docker compose.") from None
    home = STATE / "postgres-programs"
    native = home / "node_modules" / package / "native" / "bin"
    if not native.exists():
        home.mkdir(exist_ok=True)
        run(npm, "install", "--prefix", home, "--no-audit", "--no-fund", f"{package}@{POSTGRES}")
    return native


def database(native):
    data, admin, application = STATE / "postgres-data", secret("pg-admin"), secret("pg-suite")
    if not (data / "PG_VERSION").exists():
        run(native / "initdb", "-D", data, "-U", "ais_admin", "--encoding=UTF8", "--locale=C",
            "--auth=scram-sha-256", f"--pwfile={admin}")  # fmt: skip
    running = subprocess.run(
        [str(native / "pg_ctl"), "status", "-D", str(data)], check=False, capture_output=True
    )
    if running.returncode:
        run(native / "pg_ctl", "-D", data, "-l", STATE / "postgres.log", "-w",
            "-o", f"-h 127.0.0.1 -p {PORT}", "start")  # fmt: skip
    password = application.read_text(encoding="utf-8")
    with psycopg.connect(host="127.0.0.1", port=PORT, user="ais_admin", dbname="postgres",
                         password=admin.read_text(encoding="utf-8"), autocommit=True) as db:  # fmt: skip
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='suite'").fetchone():
            db.execute(sql.SQL("CREATE ROLE suite LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}")
                       .format(sql.Literal(password)))  # fmt: skip
        if not db.execute("SELECT 1 FROM pg_database WHERE datname='ais_portal_test'").fetchone():
            db.execute("CREATE DATABASE ais_portal_test OWNER suite")
    url = URL.create(
        "postgresql+psycopg", "suite", password, "127.0.0.1", int(PORT), "ais_portal_test"
    )
    return data, url.render_as_string(hide_password=False)


def stale_portal():
    """Build when there is no build yet, or when a portal source changed since the last one.

    Folders count too: removing or renaming a file changes the date of the folder that held it."""
    portal = ROOT / "apps/dashboard"
    built = portal / ".next/BUILD_ID"
    if not (portal / ".next/standalone").exists() or not built.exists():
        return True
    sources = [portal / name for name in ("app", "lib", "public")]
    sources += [portal / name for name in ("next.config.ts", "proxy.ts", "package.json")]
    newest = max(
        (
            f.stat().st_mtime
            for top in sources
            if top.exists()
            for f in ([top] if top.is_file() else [top, *top.rglob("*")])
        ),
        default=0,
    )
    return newest > built.stat().st_mtime


def main():
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("Install Node.js 24 first.")
    STATE.mkdir(exist_ok=True)
    native = programs(npm)
    if not (ROOT / "node_modules").exists():
        run(npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund")
    if stale_portal():
        run(npm, "run", "build", "-w", "apps/dashboard")
    data, url = database(native)
    stack = subprocess.Popen(
        [sys.executable, str(ROOT / "apps/dashboard/local/stack.py")],
        cwd=ROOT,
        env={**os.environ, "AIS_PORTAL_DATABASE_URL": url, "PYTHONUTF8": "1"},
    )
    try:
        return stack.wait()
    except KeyboardInterrupt:
        return stack.wait()
    finally:
        run(native / "pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    raise SystemExit(main())
