"""The private pilot as Compose really renders it: exposure, hardening, separation of secrets."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PILOT = ROOT / "infrastructure/pilot"


@pytest.fixture(scope="module")
def config(tmp_path_factory):
    docker = shutil.which("docker")
    if not docker:
        pytest.skip("Compose CLI unavailable")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AIS_", "COMPOSE_"))}
    env["AIS_STATE"] = str(tmp_path_factory.mktemp("state"))
    done = subprocess.run(
        [docker, "compose", "-f", str(PILOT / "compose.yml"), "--profile", "*", "config"]
        + ["--format", "json"],
        env=env,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_only_the_proxy_is_reachable_and_on_loopback_by_default(config):
    published = {
        (name, port["host_ip"], port["target"])
        for name, service in config["services"].items()
        for port in service.get("ports", [])
    }
    assert {p[1] for p in published} == {"127.0.0.1"}
    assert {p[0] for p in published} == {"proxy", "prometheus", "alertmanager"}
    assert config["networks"]["data"]["internal"] and config["networks"]["monitoring"]["internal"]
    assert "edge" not in config["services"]["db"]["networks"]


def test_every_service_is_hardened(config):
    for name, service in config["services"].items():
        assert service["cap_drop"] == ["ALL"], name
        assert "no-new-privileges:true" in service["security_opt"], name
        assert not service.get("privileged") and "docker.sock" not in json.dumps(service), name
        assert service["mem_limit"], name
        # Downloaded images are fixed by digest; the others are built here.
        image = service["image"]
        assert "@sha256:" in image or image.endswith(":local"), name


def test_each_service_gets_only_its_own_password(config):
    held = {
        name: {s["source"] for s in service.get("secrets", [])}
        for name, service in config["services"].items()
    }
    assert held["api"] == {"db_runtime"}
    assert not {"db_admin", "db_owner"} & (held["proxy"] | held["dashboard"] | held["backup"])
    assert all("db_admin" not in s for name, s in held.items() if name != "db")
    for name, service in config["services"].items():
        for key, value in (service.get("environment") or {}).items():
            assert "PASSWORD" not in key or str(value).startswith("/run/secrets/"), (name, key)
    keys = [v for v in config["services"]["api"]["volumes"] if v["target"] == "/srv/keys"]
    assert keys[0]["read_only"]
    environment = config["services"]["api"]["environment"]
    assert environment["AIS_DEV_MODE"] == "0" and environment["AIS_MIGRATE"] == "0"


def test_every_alert_has_a_procedure():
    alerts = (PILOT / "monitoring/alerts.yml").read_text(encoding="utf-8")
    sections = set(
        re.findall(r"^## (.+)$", (ROOT / "docs/runbook.md").read_text("utf-8"), re.MULTILINE)
    )
    named = set(re.findall(r'runbook: "([^"]+)"', alerts))
    assert len(re.findall("- alert:", alerts)) == len(re.findall("runbook:", alerts))
    assert named and named <= {s.lower().replace(" ", "-") for s in sections}


def test_dangerous_settings_are_refused(tmp_path, monkeypatch):
    from infrastructure.pilot import pilot

    monkeypatch.setattr(pilot, "SETTINGS", tmp_path / "pilot.env")
    for line, good in (
        ("AIS_EDGE_PER_10S=100000", True),
        ("AIS_EDGE_PER_10S=100000000", False),
        ("AIS_WORKERS=0", False),
        ("AIS_WORKERS=13", False),
    ):
        pilot.SETTINGS.write_text(pilot.DEFAULTS + line + "\n", encoding="utf-8")
        if good:
            assert pilot.settings()["AIS_EDGE_PER_10S"] == "100000"
        else:
            with pytest.raises(SystemExit, match="must be between"):
                pilot.settings()


def test_no_state_in_the_repository():
    assert (PILOT / ".gitignore").read_text().split() == ["state/"]
