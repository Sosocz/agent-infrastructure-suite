"""Run the extracted API source distribution on a disposable local Compose project."""

import json
import os
import secrets
import subprocess
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

from scripts.compose_check import PROFILES, RLS, SEED, check_products


def main():
    root = Path(".local/t72-packaged-" + uuid4().hex).resolve()
    root.mkdir()
    with ZipFile(
        __import__("sys").argv[1]
        if len(__import__("sys").argv) > 1
        else "dist/t72-c1-integration/ais-v6-server.zip"
    ) as archive:
        for name in archive.namelist():
            target = root / name
            if not target.is_relative_to(root):
                raise ValueError("unsafe path")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(name))
    project = "aist72" + uuid4().hex[:12]
    env = dict(
        os.environ,
        AIS_POSTGRES_PASSWORD=secrets.token_hex(24),
        AIS_DB_PASSWORD=secrets.token_hex(24),
        AIS_DEV_MODE="0",
        AIS_PLANS_FILE="",
        COMPOSE_DISABLE_ENV_FILE="1",
    )
    override = 'services:\n  api:\n    build:\n      args:\n        AIS_PROFILE: topology\n    ports: !override ["127.0.0.1::8000"]\n'

    def compose(*args):
        return subprocess.check_output(
            ["docker", "compose", "-p", project, "-f", "docker-compose.yml", "-f", "-", *args],
            input=override,
            text=True,
            cwd=root,
            env=env,
            timeout=420,
        ).strip()

    try:
        compose("up", "--build", "--wait", "--wait-timeout", "120")
        base = "http://" + compose("port", "api", "8000")
        roles = {p: ["manager"] for p in PROFILES}
        roles["sync"].append("agent")
        for p in ("verify", "audit"):
            roles[p].append("observer")
        pair = json.loads(compose("exec", "-T", "api", "python", "-c", SEED % repr(roles)))
        check_products(base, pair)
        compose("exec", "-T", "api", "python", "-c", RLS)
        compose("down", "--timeout", "10")
        compose("up", "--no-build", "--wait", "--wait-timeout", "90")
        print(
            "Extracted API/MCP Compose, six profiles, two tenants, RLS and restart OK", flush=True
        )
    finally:
        compose("down", "--timeout", "5", "--rmi", "local", "--volumes")


if __name__ == "__main__":
    main()
