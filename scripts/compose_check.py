"""Run from the root with python -m scripts.compose_check and test dependencies."""

import json
import os
import secrets
import subprocess
from pathlib import Path
from uuid import uuid4

import httpx

from tests.api.test_six_profiles import PROFILES, run_profile

ROOT = Path(__file__).resolve().parents[1]
OVERRIDE = """
services:
  api:
    build:
      args:
        AIS_PROFILE: topology
    ports: !override ["127.0.0.1::8000"]
  dashboard:
    ports: !override ["127.0.0.1::3000"]
    healthcheck:
      interval: 3s
      retries: 12
"""
SEED = """
import json
from uuid import uuid4
from backend.serve import configure
configure()
from backend.core import issue
def tenant():
    org = uuid4().hex
    return {p:{r:issue(org,r,[p]) for r in roles} for p,roles in %s.items()}
print(json.dumps([tenant(),tenant()]))
"""


RLS = """
from backend.serve import configure
configure()
from backend.core import engine
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
with engine.connect() as c:
    with c.begin():
        assert not c.scalar(text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"))
        ids = c.scalars(text("SELECT DISTINCT org FROM api_keys")).all()
        assert len(ids)==2
    for org, foreign in (ids, ids[::-1]):
        with c.begin():
            c.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": org})
            for table in ("resources","usage_log","sync_events"):
                assert c.scalars(text("SELECT DISTINCT org FROM "+table)).all()==[org], table
            try:
                with c.begin_nested():
                    c.execute(text("INSERT INTO resources(org,kind,id,body) VALUES (:org,'probe','test','{}')"),{"org":foreign})
            except DBAPIError as e:
                assert e.orig.sqlstate=="42501"
            else:
                raise AssertionError("foreign write accepted")
        with c.begin():
            assert c.scalar(text("SELECT count(*) FROM resources"))==0
    with c.begin():
        assert c.execute(text("UPDATE api_keys SET revoked=true WHERE org=:org"),{"org":ids[0]}).rowcount>0
        print(c.scalar(text("SELECT id FROM api_keys WHERE org=:org AND role='manager' AND 'sync'=ANY(modules)"),{"org":ids[0]}))
"""


def check_products(base, pair):
    probes = []
    with httpx.Client(base_url=base + "/v1/", trust_env=False) as api:
        for product in PROFILES:
            paths = []
            readers = []
            for tenant in pair:
                creds = tenant[product]
                key = creds["manager"][1]
                result = run_profile(base, product, key, creds.__getitem__)
                reader = key
                if product == "sync":
                    path = "sync/" + result["workspace"] + "/members"
                    reader = creds["agent"][1]
                elif product == "transfers":
                    response = api.post(
                        "transfers/export",
                        headers={"X-API-Key": key},
                        json={"goal": "demo", "dependencies": {"a": []}},
                    )
                    response.raise_for_status()
                    path = "transfers/" + response.json()["id"]
                else:
                    path = product + "/" + result["id"]
                    if product in ("audit", "verify"):
                        path += "/status"
                paths.append(path)
                readers.append(reader)
            assert paths[0] != paths[1], product
            wrong = "audit" if product == "verify" else "verify"
            for idx, path in enumerate(paths):
                for token, status in [
                    (readers[idx], 200),
                    (readers[1 - idx], 404),
                    (pair[idx][wrong]["manager"][1], 403),
                    (None, 401),
                ]:
                    response = api.get(path, headers={"X-API-Key": token} if token else {})
                    assert response.status_code == status, (
                        product,
                        idx,
                        status,
                        response.status_code,
                    )
            probes.append((paths, readers))
            print(product, "OK", flush=True)
    return probes


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    if os.getenv("DOCKER_HOST") or os.getenv("DOCKER_CONTEXT"):
        raise RuntimeError("Use the local default Docker context")
    endpoint = subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True
    ).strip()
    if not endpoint.startswith(("npipe:////./pipe/", "unix:///")):
        raise RuntimeError("Local Docker only")
    project = "aischeck" + uuid4().hex[:12]
    env = dict(
        os.environ,
        AIS_POSTGRES_PASSWORD=secrets.token_hex(24),
        AIS_DB_PASSWORD=secrets.token_hex(24),
        AIS_DEV_MODE="0",
        AIS_PLANS_FILE="",
        COMPOSE_DISABLE_ENV_FILE="1",
    )

    def compose(*args):
        return subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                project,
                "-f",
                "docker-compose.yml",
                "-f",
                "-",
                "--profile",
                "dashboard",
                *args,
            ],
            cwd=ROOT,
            input=OVERRIDE,
            text=True,
            stdout=subprocess.PIPE,
            env=env,
            check=True,
            timeout=420,
        ).stdout.strip()

    def address(service, port):
        address = compose("port", service, port)
        assert address.startswith("127.0.0.1:")
        return "http://" + address

    try:
        compose("up", "--build", "--wait", "--wait-timeout", "120")
        portal = address("dashboard", "3000")
        base = address("api", "8000")
        assert httpx.get(portal, trust_env=False).status_code in (200, 307, 308)
        assert httpx.get(base + "/v1/health", trust_env=False).status_code == 200
        assert httpx.get(base + "/v1/ready", trust_env=False).status_code == 200
        for service in ("api", "dashboard"):
            assert compose("exec", "-T", service, "id", "-u") != "0"
        roles = {p: ["manager"] for p in PROFILES}
        roles["sync"].append("agent")
        for p in ("verify", "audit"):
            roles[p].append("observer")
        pair = json.loads(compose("exec", "-T", "api", "python", "-c", SEED % repr(roles)))
        probes = check_products(base, pair)
        revoked = compose("exec", "-T", "api", "python", "-c", RLS)
        assert revoked in {tenant["sync"]["manager"][0] for tenant in pair}
        # Replace every container, retaining only this random project's named volume.
        db_id = compose("ps", "-q", "db")
        compose("down", "--timeout", "10")
        compose("up", "--no-build", "--wait", "--wait-timeout", "90")
        assert db_id and db_id != compose("ps", "-q", "db")
        with httpx.Client(base_url=address("api", "8000") + "/v1/", trust_env=False) as api:
            for paths, readers in probes:
                for tenant, path, reader in zip(pair, paths, readers, strict=True):
                    expected = 401 if tenant["sync"]["manager"][0] == revoked else 200
                    assert api.get(path, headers={"X-API-Key": reader}).status_code == expected
        print("RLS, restart and revocation OK", flush=True)
    finally:
        compose("down", "--timeout", "5", "--rmi", "local", "--volumes")


if __name__ == "__main__":
    main()
