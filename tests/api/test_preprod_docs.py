"""Render both Compose stacks using placeholders only. No Docker daemon required."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_documented_preprod_commands():
    guide = (ROOT / "infrastructure/preprod/README.md").read_text(encoding="utf-8")
    commands = [line for line in guide.splitlines() if "docker compose -f" in line]
    assert len(commands) >= 6
    assert all("--env-file infrastructure/preprod/.env" in line for line in commands)
    assert all("--project-name ais-preprod" in line for line in commands)
    assert all("down -v" not in line for line in commands)


def test_separate_compose_storage():
    docker = shutil.which("docker")
    if (
        not docker
        or subprocess.run(
            [docker, "compose", "version"], check=False, capture_output=True, timeout=15
        ).returncode
    ):
        pytest.skip("Compose CLI unavailable")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AIS_", "COMPOSE_"))}
    env.update(AIS_DB_PASSWORD="test-app", AIS_POSTGRES_PASSWORD="test-admin")

    def render(*args):
        return json.loads(
            subprocess.check_output(
                [
                    docker,
                    "compose",
                    "--env-file",
                    "infrastructure/preprod/env.example",
                    "-f",
                    "docker-compose.yml",
                    "--profile",
                    "dashboard",
                    *args,
                    "config",
                    "--format",
                    "json",
                ],
                cwd=ROOT,
                env=env,
                timeout=20,
            )
        )

    dev = render()
    staging = render("-f", "infrastructure/preprod/compose.preprod.yml", "--profile", "preprod")
    assert staging["name"] == "ais-preprod"
    for resource in ("volumes", "networks"):
        existing = {v["name"] for v in dev[resource].values()}
        preprod = {v["name"] for v in staging[resource].values()}
        assert preprod and existing and preprod.isdisjoint(existing)
