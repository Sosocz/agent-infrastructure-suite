"""Run the whole AIS site on this machine: PostgreSQL database, API, demo organization, portal.

    python apps/dashboard/local/stack.py            # prepare, then run API and portal until Ctrl+C
    python apps/dashboard/local/stack.py --dev      # same, with `next dev`
    python apps/dashboard/local/stack.py --api      # API only

Everything stays on 127.0.0.1. The database is dedicated (`ais_portal_test`) and disposable. The demo
organization is created through the public API, the way a customer would do it: two people, one manager
key, one observer key issued by the second person. Keys and the demo password are written to
`.local/portal/demo.json`, which git ignores, and are never printed.

Set AIS_PORTAL_DATABASE_URL to use your own PostgreSQL database; its name must end in `_test`, because
the local payment simulator refuses any other database.
"""

import argparse
import hashlib
import json
import os
import pathlib
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[3]
STATE = ROOT / ".local" / "portal"
DEMO = STATE / "demo.json"
DATABASE = "ais_portal_test"
HERE = pathlib.Path(__file__).resolve().parent
API_PORT = int(os.getenv("AIS_PORTAL_API_PORT", "8010"))
WEB_PORT = int(os.getenv("AIS_PORTAL_WEB_PORT", "3000"))
LAB_PORT = int(os.getenv("AIS_LAB_PORT", "8095"))
API = f"http://127.0.0.1:{API_PORT}"


def database_url():
    given = os.getenv("AIS_PORTAL_DATABASE_URL")
    if given:
        return given
    # The repository's embedded development cluster (.local/pg.py), when this checkout has one.
    helper, password = ROOT / ".local" / "pg.py", ROOT / ".local" / "db-password"
    application = ROOT / ".local" / "url"
    if not helper.exists():
        raise SystemExit("Set AIS_PORTAL_DATABASE_URL to a PostgreSQL 17 database ending in _test.")
    subprocess.run([sys.executable, str(helper), "start"], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL)
    import psycopg

    base = application.read_text().strip()
    host = base.rsplit("@", 1)[1].split("/", 1)[0]
    admin = f"postgresql://suite_admin:{password.read_text()}@{host}/postgres"
    with psycopg.connect(admin, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", [DATABASE]).fetchone():
            conn.execute(f"CREATE DATABASE {DATABASE} OWNER suite")
    return base.rsplit("/", 1)[0] + "/" + DATABASE


def environment():
    keys = STATE / "keys"
    keys.mkdir(parents=True, exist_ok=True)
    keys.chmod(0o700)  # the server refuses a key folder that others can read
    return {
        **os.environ,
        "DATABASE_URL": database_url(),
        "AIS_DEV_MODE": "1",
        "AIS_PAYMENT_MODE": "local_test",
        "AIS_PLANS_FILE": str(HERE / "plans.json"),
        "AIS_TEST_BILLING_FILE": str(HERE / "billing.json"),
        "AIS_SIGNING_KEY_DIR": str(keys),
        "PYTHONUTF8": "1",
    }


def call(method, path, body=None, *, session=None, key=None, expected=(200,)):
    headers = {"Content-Type": "application/json"}
    if session:
        headers["Authorization"] = "Bearer " + session
    if key:
        headers["X-API-Key"] = key
    request = urllib.request.Request(
        API + "/v1/" + path,
        method=method,
        headers=headers,
        data=None if body is None else json.dumps(body).encode(),
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        if error.code in expected:
            return None
        raise SystemExit(f"{method} {path}: HTTP {error.code} {error.read().decode()[:300]}") from None


def person(email, organization):
    password = secrets.token_urlsafe(18)
    out = call("POST", "account/signup",
               {"email": email, "password": password, "organization": organization})
    call("POST", "account/verify-email", {"token": out["email_verification"]["token"]})
    return {"email": email, "password": password, "session": out["session_token"],
            "org": out["organization"]["id"]}


def seed():
    """Create the demo organization once, through the same calls a customer makes."""
    if DEMO.exists():
        saved = json.loads(DEMO.read_text(encoding="utf-8"))
        me = call("POST", "account/login",
                  {"email": saved["login"]["email"], "password": saved["login"]["password"]},
                  expected=(401, 422))
        if me:
            return saved
    tag = secrets.token_hex(3)
    owner = person(f"demo-{tag}@example.test", "Demo organization")
    checker = person(f"checker-{tag}@example.test", "Checker")
    org = owner["org"]
    sent = call("POST", f"orgs/{org}/invitations",
                {"email": checker["email"], "role": "developer"}, session=owner["session"])
    call("POST", "account/invitations/accept", {"token": sent["invitation"]["token"]},
         session=checker["session"])

    def issue(who, name, role, modules):
        return call("POST", f"orgs/{org}/api-keys", {"name": name, "role": role, "modules": modules},
                    session=who["session"])

    engines = issue(owner, "site-demo", "manager", ["verify", "independence", "topology"])
    observer = issue(checker, "site-demo-checker", "observer", ["verify"])
    mission = ["coverage", "contracts", "economics", "failures", "datasets", "knowledge"]
    manager = issue(owner, "sample-manager", "manager", mission)["key"]
    agent = issue(owner, "sample-agent", "agent", mission)["key"]
    proofs = issue(checker, "sample-observer", "observer", mission)["key"]
    samples(manager, agent, proofs)
    data = {
        "login": {"email": owner["email"], "password": owner["password"]},
        "org": org,
        "manager_key": engines["key"],
        "observer_key": observer["key"],
        "observer_id": observer["id"],
    }
    DEMO.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def samples(manager, agent, observer):
    """Sample records for the console, computed by the real engines from synthetic input."""

    def items(names):
        return [{"item": n, "status": "success", "sha256": hashlib.sha256(n.encode()).hexdigest(),
                 "format": "json"} for n in names]

    def mission(name, total, proven, amount, critical=()):
        names = [f"{name.split()[1]}-{i:03}" for i in range(1, total + 1)]
        job = call("POST", "contracts/missions", {
            "job": {"name": name, "items": dict.fromkeys(names, 1),
                    "critical": [names[i] for i in critical]},
            "contract": {"minimum_coverage": "0.95", "maximum_cost_micros": 5_000_000},
        }, key=manager)["id"]
        call("POST", "events", {"job_id": job, "event_id": "claim",
                                "data": {"items": items(names)}}, key=agent)
        call("POST", "events", {"job_id": job, "event_id": "proof",
                                "data": {"items": items(names[:proven])}}, key=observer)
        call("POST", "events", {"job_id": job, "event_id": "bill", "data": {"charges": [
            {"charge_id": "1", "amount_micros": amount, "category": "model", "basis": "billed",
             "attempt": "1", "model": "model-a", "outcome": "success"}]}}, key=observer)
        return job

    call("POST", f"jobs/{mission('Sample invoices', 40, 40, 1_840_000, [39])}/close", key=manager)
    call("POST", f"jobs/{mission('Sample contracts', 25, 21, 2_310_000, [24])}/close", key=manager)
    mission("Sample tickets", 60, 33, 960_000)
    call("POST", "failures", {"task": "Extract totals from a scanned PDF", "environment": "linux",
                              "model": "model-a", "method": "pdf-text-layer",
                              "cause": "empty text layer"}, key=manager)
    call("POST", "datasets/register", {"content_b64": "aWQsYW1vdW50CjEsMTAK", "source": "sample-export",
                                       "license": "MIT", "personal_data": False}, key=manager)
    call("POST", "knowledge", {"source": "sample-price-list", "version": "2026-12",
                               "ttl_seconds": 7 * 86400}, key=manager)


def wait(url, process, name):
    for _ in range(240):
        if process.poll() is not None:
            raise SystemExit(f"{name} stopped, see {STATE / (name + '.log')}")
        try:
            urllib.request.urlopen(url, timeout=2).read()
            return
        except urllib.error.HTTPError:
            return
        except OSError:
            time.sleep(0.5)
    raise SystemExit(f"{name} did not answer on {url}")


def start(name, command, env, cwd):
    log = (STATE / f"{name}.log").open("w", encoding="utf-8")
    return subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT)


def lab():
    """The laboratory's engine service: stdlib, no account, no data, read-only, loopback."""
    command = [sys.executable, str(ROOT / "research" / "next" / "serve.py"), str(LAB_PORT)]
    return start("lab", command, {**os.environ, "PYTHONUTF8": "1"}, ROOT / "research" / "next")


def portal(dev, demo):
    web = ROOT / "apps" / "dashboard"
    env = {
        **os.environ,
        "AIS_API_URL": API,
        "AIS_LAB_URL": f"http://127.0.0.1:{LAB_PORT}",
        "AIS_PORTAL_INSECURE_COOKIES": "1",  # plain HTTP on loopback only
        "AIS_DEMO_MANAGER_KEY": demo["manager_key"],
        "AIS_DEMO_OBSERVER_KEY": demo["observer_key"],
        "AIS_DEMO_OBSERVER_ID": demo["observer_id"],
        "NEXT_TELEMETRY_DISABLED": "1",
        "HOSTNAME": "127.0.0.1",
        "PORT": str(WEB_PORT),
    }
    node = shutil.which("node")
    if dev:
        binary = ROOT / "node_modules" / "next" / "dist" / "bin" / "next"
        command = [node, str(binary), "dev", "--port", str(WEB_PORT), "--hostname", "127.0.0.1"]
        return start("web", command, env, web)
    standalone = web / ".next" / "standalone" / "apps" / "dashboard"
    if not standalone.exists():
        raise SystemExit("Build the portal first: npm run build -w apps/dashboard")
    shutil.copytree(web / ".next" / "static", standalone / ".next" / "static", dirs_exist_ok=True)
    return start("web", [node, str(standalone / "server.js")], env, standalone)


def main():
    options = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    options.add_argument("--dev", action="store_true", help="run the portal with next dev")
    options.add_argument("--api", action="store_true", help="run only the API")
    args = options.parse_args()
    STATE.mkdir(parents=True, exist_ok=True)
    env = environment()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)
    if not any((STATE / "keys").iterdir()):
        subprocess.run([sys.executable, "-m", "backend.admin", "signing-key", "init"], cwd=ROOT,
                       env=env, check=True, stdout=subprocess.DEVNULL)
    running = [start("api", [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1",
                             "--port", str(API_PORT), "--no-access-log"], env, ROOT)]
    try:
        wait(API + "/v1/ready", running[0], "api")
        demo = seed()
        print(f"API     {API}  (OpenAPI at /docs)", flush=True)
        if not args.api:
            running.append(lab())
            wait(f"http://127.0.0.1:{LAB_PORT}/catalogue", running[1], "lab")
            running.append(portal(args.dev, demo))
            wait(f"http://127.0.0.1:{WEB_PORT}/", running[2], "web")
            print(f"Portal  http://127.0.0.1:{WEB_PORT}", flush=True)
            print(f"Lab     http://127.0.0.1:{WEB_PORT}/lab  (engines on {LAB_PORT})", flush=True)
        print(f"Demo account: see {DEMO}", flush=True)
        while all(p.poll() is None for p in running):
            time.sleep(1)
        raise SystemExit("A process stopped. Logs are in " + str(STATE))
    except KeyboardInterrupt:
        pass
    finally:
        for process in reversed(running):
            process.terminate()


if __name__ == "__main__":
    main()
