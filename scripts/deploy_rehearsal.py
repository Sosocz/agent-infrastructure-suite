"""Rehearse the free deployment of render.yaml locally, with the same images, settings and order.

    docker build --build-arg AIS_PROFILE=topology -t ais-api:free .
    docker build -f apps/dashboard/Dockerfile -t ais-portal:free .
    python scripts/deploy_rehearsal.py

What it reproduces from docs/deploy-free.md, against a disposable PostgreSQL that stands in for Neon:
a dedicated unprivileged runtime login, migrations run once by the owner login, the signing key created
once and then given to the API as a secret, an API without persistent disk (AIS_MIGRATE=0, PORT set by
the host), a portal pointed at the API. Then: the smoke test, a Verify mission whose certificate is signed
and checked, and the same check after the API container is recreated from scratch (what a free instance
does on every restart). What it cannot reproduce: TLS, Neon itself, Render's proxy, sleeping instances.
Every container and the network are removed at the end. Passwords and the key are never printed.
"""

import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = secrets.token_hex(4)
NET, DB, API, PORTAL = (f"ais-rehearsal-{RUN}", f"ais-r-db-{RUN}", f"ais-r-api-{RUN}", f"ais-r-portal-{RUN}")
results = []


def docker(*args, check=True, env=None, capture=True):
    out = subprocess.run(["docker", *args], check=False, env=env, capture_output=capture, text=True)
    if check and out.returncode:
        raise SystemExit(f"docker {args[0]} failed: {(out.stderr or '').strip()[-300:]}")
    return out


def check(name, ok):
    results.append((name, bool(ok)))
    print(("OK   " if ok else "FAIL ") + name, flush=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(url, seconds=120):
    for _ in range(seconds):
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status == 200:
                    return True
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(1)
    return False


def call(base, method, path, body=None, key=None, session=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["X-API-Key"] = key
    if session:
        headers["Authorization"] = "Bearer " + session
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + "/v1/" + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def start_api(env, port):
    docker("rm", "-f", API, check=False)
    docker(
        "run", "-d", "--name", API, "--network", NET, "-p", f"127.0.0.1:{port}:10000",
        "-e", "DATABASE_URL", "-e", "AIS_SIGNING_KEY_PEM", "-e", "AIS_SIGNING_KEY_DIR=/tmp/ais-keys",
        "-e", "AIS_MIGRATE=0", "-e", "PORT=10000", "-e", "AIS_DEV_MODE=0", "ais-api:free", env=env,
    )
    return wait(f"http://127.0.0.1:{port}/v1/ready")


def mission(base, manager, observer, observer_id):
    files = {"report.pdf": b"%PDF-1.7 quarterly report", "data.csv": b"id,amount\n1,10\n"}
    digest = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    spec = {
        "request_id": "rehearsal-" + uuid.uuid4().hex, "revision": "release-1", "observer": observer_id,
        "criterion_sha256": hashlib.sha256(b"both files present").hexdigest(),
        "artifacts": digest, "critical": ["data.csv"],
        # One member made both keys here: D-14 accepts that only when declared solo.
        "solo": True,
    }
    status, job = call(base, "POST", "verify/prepare", spec, key=manager)
    if status != 200:
        print(f"verify/prepare answered HTTP {status}")
        return None, (None, None)
    for n, item in enumerate(files):
        body = {"job_id": job["id"], "scope": job["scope"], "event_id": f"check-{n}",
                "data": {"items": [{"item": item, "status": "success", "sha256": digest[item]}]}}
        call(base, "POST", "verify/observe", body, key=observer)
    final = call(base, "POST", f"verify/{job['id']}/finalize", {}, key=manager)[1] or {}
    receipt = call(base, "POST", f"verify/{job['id']}/certificate", {}, key=manager)[1]
    return job["id"], (final.get("decision"), receipt)


def main():
    env = dict(os.environ)
    owner_pw, api_pw = secrets.token_urlsafe(18), secrets.token_urlsafe(18)
    api_port, portal_port = free_port(), free_port()
    try:
        docker("network", "create", NET)
        env["POSTGRES_PASSWORD"] = owner_pw
        docker("run", "-d", "--name", DB, "--network", NET, "-e", "POSTGRES_USER=neondb_owner",
               "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB=neondb", "ais-db:test", env=env)
        for _ in range(60):
            if docker("exec", DB, "pg_isready", "-h", "127.0.0.1", "-U", "neondb_owner", check=False).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        # Step 2 of docs/deploy-free.md: the runtime login, created by the owner with SQL only.
        env["API_PW"] = api_pw
        sql = docker(
            "exec", "-e", "API_PW", DB, "sh", "-c",
            "psql -v ON_ERROR_STOP=1 -U neondb_owner -d neondb -v pw=\"$API_PW\" "
            "-c \"SELECT 1\" >/dev/null && echo \"CREATE ROLE ais_api LOGIN PASSWORD :'pw' NOSUPERUSER "
            "NOBYPASSRLS NOCREATEDB NOCREATEROLE; REVOKE CREATE ON SCHEMA public FROM PUBLIC;\" | "
            "psql -v ON_ERROR_STOP=1 -U neondb_owner -d neondb -v pw=\"$API_PW\"",
            env=env, check=False,
        )
        check("runtime login created by SQL", sql.returncode == 0)
        owner_url = f"postgres://neondb_owner:{owner_pw}@{DB}:5432/neondb"
        env["DATABASE_URL"] = owner_url
        # Step 3: migrations and runtime grants, once, with the owner login.
        migrate = docker("run", "--rm", "--network", NET, "-e", "DATABASE_URL", "ais-api:free",
                         "python", "-m", "backend.admin", "migrate", "--runtime", "ais_api", env=env, check=False)
        check("migrate --runtime ais_api with a postgres:// address", migrate.returncode == 0
              and json.loads(migrate.stdout.strip().splitlines()[-1]).get("runtime_grants") == "applied")
        # Step 4: the signing key, created once; its PEM becomes the AIS_SIGNING_KEY_PEM secret.
        key = docker("run", "--rm", "--network", NET, "-e", "DATABASE_URL", "-e", "AIS_SIGNING_KEY_DIR=/tmp/k",
                     "ais-api:free", "sh", "-c",
                     "mkdir -m 700 /tmp/k && python -m backend.admin signing-key init >/dev/null && cat /tmp/k/*.pem",
                     env=env, check=False)
        check("signing key created", key.returncode == 0 and "BEGIN PRIVATE KEY" in key.stdout)
        env["AIS_SIGNING_KEY_PEM"] = key.stdout.strip()
        env["DATABASE_URL"] = f"postgres://ais_api:{api_pw}@{DB}:5432/neondb?sslmode=disable"
        api = f"http://127.0.0.1:{api_port}"
        check("API starts as ais_api without migrating, on the host PORT", start_api(env, api_port))
        env["AIS_API_URL"] = f"http://{API}:10000"
        docker("run", "-d", "--name", PORTAL, "--network", NET, "-p", f"127.0.0.1:{portal_port}:10000",
               "-e", "AIS_API_URL", "-e", "PORT=10000", "ais-portal:free", env=env)
        portal = f"http://127.0.0.1:{portal_port}"
        check("portal answers", wait(portal + "/"))
        # The key was written owner-only into a private folder, as the issuer requires.
        inspect = docker("exec", API, "sh", "-c", "stat -c %a /tmp/ais-keys /tmp/ais-keys/*.pem", check=False)
        check("key restored owner-only (700 folder, 600 file)", inspect.stdout.split() == ["700", "600"])
        verify = f"docker exec {API} python -m backend.admin verify-email {{email}}"
        smoke = subprocess.run([sys.executable, str(ROOT / "scripts/smoke.py"), "--api", api, "--portal", portal,
                                "--verify-cmd", verify], capture_output=True, text=True, check=False)
        print(smoke.stdout.strip())
        check("smoke test", smoke.returncode == 0)
        # Keys for a Verify mission.
        email = f"rehearsal-{uuid.uuid4().hex[:8]}@example.test"
        status, out = call(api, "POST", "account/signup",
                           {"email": email, "password": uuid.uuid4().hex, "organization": "Rehearsal"})
        session, org = out["session_token"], out["organization"]["id"]
        subprocess.run(verify.format(email=email).split(), capture_output=True, check=False)
        keys = {}
        for role in ("manager", "observer"):
            keys[role] = call(api, "POST", f"orgs/{org}/api-keys",
                              {"name": "r-" + role, "role": role, "modules": ["verify"]}, session=session)[1]
        observer_id = keys["observer"].get("id") or keys["observer"].get("api_key", {}).get("id")
        job, (decision, receipt) = mission(api, keys["manager"]["key"], keys["observer"]["key"], observer_id)
        check("Verify mission accepted", decision == "accept")
        checked = call(api, "POST", f"verify/{job}/check", receipt, key=keys["manager"]["key"])[1] or {}
        check("certificate signed and valid", checked.get("signature_valid") is True)
        # A free instance loses its disk on every restart: recreate the container and check again.
        check("API recreated from scratch", start_api(env, api_port))
        again = call(api, "POST", f"verify/{job}/check", receipt, key=keys["manager"]["key"])[1] or {}
        check("old certificate still valid after the restart", again.get("signature_valid") is True)
        job2, (decision2, receipt2) = mission(api, keys["manager"]["key"], keys["observer"]["key"], observer_id)
        signed = call(api, "POST", f"verify/{job2}/check", receipt2, key=keys["manager"]["key"])[1] or {}
        check("new certificate signed after the restart", decision2 == "accept" and signed.get("signature_valid") is True)
    finally:
        docker("rm", "-f", PORTAL, API, DB, check=False)
        docker("network", "rm", NET, check=False)
    failed = [name for name, ok in results if not ok]
    print(f"{len(results) - len(failed)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
