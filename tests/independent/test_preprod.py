"""Exercise Compose's actual merge and interpolation without a Docker daemon."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def compose():
    docker = shutil.which("docker")
    if (
        not docker
        or subprocess.run(
            [docker, "compose", "version"], check=False, capture_output=True, timeout=15
        ).returncode
    ):
        pytest.skip("Compose CLI unavailable")
    # Use the blank template even when developers have a populated .env.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AIS_", "COMPOSE_"))}
    env["AIS_DEV_MODE"] = "1"
    env["AIS_PORTAL_INSECURE_COOKIES"] = "1"

    def render(*options, **settings):
        return subprocess.run(
            [
                docker,
                "compose",
                "--env-file",
                "infrastructure/preprod/env.example",
                "-f",
                "docker-compose.yml",
                "-f",
                "infrastructure/preprod/compose.preprod.yml",
                "--profile",
                "dashboard",
                "--profile",
                "preprod",
                *options,
                "config",
                "--format",
                "json",
            ],
            cwd=ROOT,
            check=False,
            env=env | settings,
            capture_output=True,
            timeout=20,
        )

    return render


def test_preprod_requires_both_credentials(compose):
    for missing, supplied in (
        ("AIS_DB_PASSWORD", "AIS_POSTGRES_PASSWORD"),
        ("AIS_POSTGRES_PASSWORD", "AIS_DB_PASSWORD"),
    ):
        result = compose(**{supplied: "fixture"})
        assert result.returncode != 0
        assert missing.encode() in result.stderr


def test_preprod_merged_config(compose):
    result = compose(AIS_DB_PASSWORD="app-fixture", AIS_POSTGRES_PASSWORD="owner-fixture")
    result.check_returncode()
    services = json.loads(result.stdout)["services"]
    published = [
        (name, port["host_ip"], str(port["published"]), port["target"])
        for name, spec in services.items()
        for port in spec.get("ports", [])
    ]
    assert published == [("proxy", "127.0.0.1", "443", 443)]
    assert all(spec.get("network_mode") != "host" for spec in services.values())
    api = services["api"]["environment"]
    assert api["AIS_DEV_MODE"] == "0"
    assert api["AIS_MAIL_BACKEND"] == "disabled"
    assert int(api["AIS_RATE_KEY_PER_SECOND"]) > 0
    assert int(api["AIS_RATE_ORG_PER_SECOND"]) > 0
    assert services["dashboard"]["environment"]["AIS_PORTAL_INSECURE_COOKIES"] == "0"
    for name, spec in services.items():
        if name != "db":
            assert "owner-fixture" not in json.dumps(spec)
        if name not in ("db", "api"):
            assert "app-fixture" not in json.dumps(spec)
    mounts = [
        (name, volume) for name, spec in services.items() for volume in spec.get("volumes", [])
    ]
    assert [(name, v["target"]) for name, v in mounts if v["source"] == "signing-keys"] == [
        ("api", api["AIS_SIGNING_KEY_DIR"])
    ]
    assert any(
        name == "api" and v["target"] == api["AIS_PLANS_FILE"] and v.get("read_only")
        for name, v in mounts
    )


def test_documented_project_overrides_developer_environment(compose):
    result = compose(
        "--project-name",
        "ais-preprod",
        COMPOSE_PROJECT_NAME="development",
        AIS_DB_PASSWORD="app-fixture",
        AIS_POSTGRES_PASSWORD="owner-fixture",
    )
    result.check_returncode()
    model = json.loads(result.stdout)
    assert model["name"] == "ais-preprod"
    targets = {"db": "/var/lib/postgresql/data", "api": "/srv/keys", "proxy": "/data"}
    resolved = set()
    for service, directory in targets.items():
        (volume,) = (
            mount for mount in model["services"][service]["volumes"] if mount["target"] == directory
        )
        assert volume["type"] == "volume"
        resource = model["volumes"][volume["source"]]
        assert not resource.get("external")
        assert resource["name"].startswith("ais-preprod_")
        resolved.add(resource["name"])
    assert len(resolved) == len(targets)
