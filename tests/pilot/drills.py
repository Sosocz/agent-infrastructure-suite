"""Break a disposable pilot for real, and measure what customers see. DESTROYS THE DATABASE of the stack.

    python tests/pilot/drills.py --yes-destroy IDENTITY_FILE [report.json] [drill ...]

IDENTITY_FILE is the private backup key. A customer keeps asking through the public address during each drill:
every answer that is not 200 is counted, and so is the longest time without a good one.
"""

import hashlib
import json
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infrastructure/pilot"))
import pilot

VALUES = pilot.settings()
HOST = VALUES["AIS_API_HOST"]
DIGEST = hashlib.sha256(b"artifact").hexdigest()
CA = pilot.output("exec", "-T", "proxy", "cat", "/data/caddy/pki/authorities/local/root.crt")


def client(key=None, timeout=60):
    return httpx.Client(
        base_url=f"https://127.0.0.1:{VALUES['AIS_HTTPS_PORT']}/v1",
        verify=ssl.create_default_context(cadata=CA + "\n"),
        headers={"Host": HOST} | ({"X-API-Key": key} if key else {}),
        timeout=timeout,
    )


def ask(http, method, path, body=None):
    return http.request(method, path, json=body, extensions={"sni_hostname": HOST})


def quiet(*args):
    return subprocess.run(args, check=False, capture_output=True, text=True)


class Customer:
    def __init__(self):
        self.org = "drill" + uuid4().hex[:8]
        manager, observer = (
            json.loads(pilot.admin_command("issue", self.org, role, "verify", "coverage"))
            for role in ("manager", "observer")
        )
        self.manager, self.observer = client(manager["key"]), client(observer["key"])
        self.manager_id, self.observer_id = manager["id"], observer["id"]
        self.accepted = []

    def mission(self):
        """Prepare, observe, close, sign and check. Returns the certificate."""

        def call(http, path, body):
            reply = ask(http, "POST", "/verify/" + path, body)
            reply.raise_for_status()
            return reply.json()

        name = uuid4().hex
        body = {
            "request_id": name,
            "revision": "v1",
            "observer": self.observer_id,
            "criterion_sha256": DIGEST,
            "artifacts": {"f": DIGEST},
            "critical": ["f"],
        }
        job = call(self.manager, "prepare", body)
        proof = {"items": [{"item": "f", "status": "success", "sha256": DIGEST}]}
        event = {"job_id": job["id"], "scope": job["scope"], "event_id": name, "data": proof}
        call(self.observer, "observe", event)
        assert call(self.manager, f"{job['id']}/finalize", {})["decision"] == "accept"
        signed = call(self.manager, f"{job['id']}/certificate", {})
        self.accepted.append((job["id"], signed))
        return job["id"], signed

    def valid(self, job, signed):
        reply = ask(self.manager, "POST", f"/verify/{job}/check", signed)
        return reply.status_code == 200 and reply.json()

    def kept(self):
        return all(
            ask(self.manager, "GET", f"/verify/{job}/status").json().get("decision") == "accept"
            for job, _ in self.accepted
        )


class Watch:
    """A customer who reads twenty times per second, on new connections, for the whole drill."""

    def __init__(self, key):
        self.key, self.bad, self.good, self.gap = key, {}, 0, 0.0
        self.stop, self.last = threading.Event(), time.monotonic()
        self.slowest = 0.0

    def __enter__(self):
        self.threads = [threading.Thread(target=self.run) for _ in range(2)]
        for t in self.threads:
            t.start()
        return self

    def run(self):
        while not self.stop.wait(0.1):
            began = time.monotonic()
            try:
                with client(self.key) as http:
                    status = ask(http, "GET", "/jobs?limit=1").status_code
            except httpx.HTTPError as exc:
                status = type(exc).__name__
            now = time.monotonic()
            self.slowest = max(self.slowest, now - began)
            if status == 200:
                self.gap, self.last = max(self.gap, now - self.last), now
                self.good += 1
            else:
                self.bad[str(status)] = self.bad.get(str(status), 0) + 1

    def __exit__(self, *_):
        self.stop.set()
        for t in self.threads:
            t.join()

    def report(self):
        return {
            "good": self.good,
            "bad": self.bad,
            "longest_gap_s": round(self.gap, 1),
            "slowest_answer_s": round(self.slowest, 1),
        }


def ready(seconds=120):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            with client(timeout=5) as http:
                if ask(http, "GET", "/ready").status_code == 200:
                    return True
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    return False


def fingerprint():
    """One digest per table, from every value of every row. Login sessions change on purpose at a restore."""
    names = pilot.sql(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1"
    ).split()
    return {
        t: pilot.sql(
            f"SELECT md5(coalesce(string_agg(r::text, '|' ORDER BY r::text), '')) FROM public.\"{t}\" r"
        )
        for t in names
        if t not in ("sessions", "request_rate", "public_rate")
    }


def latest():
    return max(p.name for p in pilot.BACKUPS.iterdir() if pilot.NAME.fullmatch(p.name))


def run_pilot(*args):
    command = [sys.executable, str(ROOT / "infrastructure/pilot/pilot.py"), *args]
    done = quiet(*command)
    if done.returncode:
        print(done.stdout[-2000:], done.stderr[-3000:])
    return done.returncode == 0, done.stdout


def worker_killed(c, _):
    script = "import os,signal;p=[int(x) for x in os.listdir('/proc') if x.isdigit() and int(x) not in (1,os.getpid()) and b'multiprocessing.spawn' in open(f'/proc/{x}/cmdline','rb').read()];os.kill(p[0],signal.SIGKILL);print(len(p))"
    with Watch(c.manager.headers["X-API-Key"]) as w:
        before = int(pilot.output("exec", "-T", "api", "python", "-c", script))
        time.sleep(15)
    count = script.replace("os.kill(p[0],signal.SIGKILL);", "")
    after = int(pilot.output("exec", "-T", "api", "python", "-c", count))
    c.mission()
    return after == before and c.kept(), w.report() | {"workers": [before, after]}


def api_restarted(c, _):
    with Watch(c.manager.headers["X-API-Key"]) as w:
        time.sleep(1)
        pilot.compose(
            "exec", "-T", "api", "python", "-c", "import os,signal;os.kill(1,signal.SIGTERM)"
        )
        time.sleep(20)
    c.mission()
    return not w.bad and c.kept(), w.report()


def database_crashed(c, _):
    c.mission()
    with Watch(c.manager.headers["X-API-Key"]) as w:
        time.sleep(1)
        stop = ("pg_ctl", "-D", "/var/lib/postgresql/data", "-m", "immediate", "stop")
        pilot.compose("exec", "-T", "db", *stop, check=False, capture_output=True)
        time.sleep(20)
    c.mission()
    return c.kept(), w.report()


def quota_reached(c, _):
    """The free plan stops at its monthly number of requests, for that organization only."""
    other = Customer()
    pilot.sql(f"UPDATE organizations SET plan='free' WHERE id='{c.org}'")
    limit = json.loads((pilot.HERE / "plans.json").read_text())["free"]["requests_per_month"]
    # Counted by a real request, then moved forward to two requests before the end.
    before = ask(c.manager, "GET", "/jobs?limit=1").status_code
    pilot.sql(f"UPDATE usage_counters SET count={limit - 2} WHERE org='{c.org}' AND module='*'")
    answers = [ask(c.manager, "GET", "/jobs?limit=1") for _ in range(4)]
    codes = [r.status_code for r in answers]
    detail, free = answers[-1].json(), ask(other.manager, "GET", "/jobs?limit=1").status_code
    pilot.sql(f"UPDATE organizations SET plan='enterprise' WHERE id='{c.org}'")
    again = ask(c.manager, "GET", "/jobs?limit=1").status_code
    good = [before, *codes, free, again] == [200, 200, 200, 429, 429, 200, 200]
    return good and detail == {"detail": "quota_exceeded"}, {
        "answers": codes,
        "other": free,
        "after_upgrade": again,
    }


def alerts():
    reply = httpx.get(f"http://127.0.0.1:{VALUES.get('AIS_PROMETHEUS_PORT', 9090)}/api/v1/alerts")
    return {
        a["labels"]["alertname"] for a in reply.json()["data"]["alerts"] if a["state"] == "firing"
    }


def await_alerts(wanted, present, seconds):
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        now = alerts()
        if (wanted <= now) if present else not (wanted & now):
            return round(time.monotonic() - began)
        time.sleep(2)
    return None


def database_down(c, _):
    """Long enough for the alerts to leave, and for a receiver on the network to get them."""
    wanted = {"ServiceDown", "DatabaseDown"}
    pilot.compose("stop", "db")
    fired = await_alerts(wanted, True, 240)
    time.sleep(12)
    got = quiet("docker", "logs", "ais-hook").stdout
    pilot.compose("start", "db")
    back = ready()
    cleared = await_alerts(wanted, False, 120)
    c.mission()
    delivered = all(name in got for name in wanted)
    return fired is not None and back and cleared is not None and delivered and c.kept(), {
        "alerts_after_s": fired,
        "delivered_to_webhook": delivered,
        "cleared_after_s": cleared,
    }


def backup_broken(c, _):
    pilot.sql("REVOKE CONNECT ON DATABASE suite FROM ais_backup", "postgres")
    before = latest()
    pilot.compose("restart", "backup")
    fired = await_alerts({"BackupFailed"}, True, 180)
    pilot.sql("GRANT CONNECT ON DATABASE suite TO ais_backup", "postgres")
    kept = latest() == before and not (pilot.BACKUPS / ".partial/manifest.txt").exists()
    good, _ = run_pilot("backup")
    cleared = await_alerts({"BackupFailed"}, False, 90)
    return fired is not None and kept and good and cleared is not None, {
        "alert_after_s": fired,
        "cleared_after_s": cleared,
    }


def passwords_rotated(c, _):
    before = {n: (pilot.SECRETS / n).read_text() for n in pilot.LOGINS}
    with Watch(c.manager.headers["X-API-Key"]) as w:
        good, _ = run_pilot("rotate-db")
    after = {n: (pilot.SECRETS / n).read_text() for n in pilot.LOGINS}
    probe = "import os,psycopg;psycopg.connect(host='db',dbname='suite',user='ais_runtime',password=os.environ['P'])"
    old = quiet(
        *(
            "docker",
            "run",
            "--rm",
            "--network",
            "ais-pilot_data",
            "-e",
            "P=" + before["db_runtime"],
        ),
        *("ais-pilot-api:local", "python", "-c", probe),
    )
    refused = "password authentication failed" in old.stderr
    c.mission()
    backed, _ = run_pilot("backup")
    changed = all(before[n] != after[n] for n in before)
    return good and refused and changed and backed and c.kept(), w.report() | {
        "old_refused": refused
    }


def signing_rotated(c, _):
    job, old = c.mission()
    good, _ = run_pilot("rotate-signing")
    second, new = c.mission()
    kids = [x["signatures"][0]["keyid"] for x in (old, new)]
    still = c.valid(job, old)
    kid = kids[1]
    run_pilot("rotate-signing")
    pilot.admin_command("signing-key", "revoke", kid)
    revoked = c.valid(second, new)
    third, last = c.mission()
    fine = bool(good and still and kids[0] != kids[1] and c.valid(third, last))
    brief = [{k: x[k] for k in ("key_state", "current_validity")} for x in (still, revoked)]
    return fine and still["signature_valid"] and brief[1]["current_validity"] == "revoked", {
        "after_rotation": brief[0],
        "after_revocation": brief[1],
    }


def mistake_undone(c, identity):
    """Somebody deletes data. Back to the last backup, without giving life back to a key revoked since."""
    c.mission()
    stolen = json.loads(pilot.admin_command("issue", c.org, "reader", "verify"))
    good, _ = run_pilot("backup")
    before, name = fingerprint(), latest()
    c.mission()
    lost = c.accepted.pop()
    pilot.admin_command("revoke", stolen["id"])
    pilot.sql(f"DELETE FROM events WHERE org='{c.org}'; DELETE FROM resources WHERE org='{c.org}'")
    broken = not c.kept()
    began = time.monotonic()
    done, text = run_pilot("restore", name, "--identity", identity)
    seconds = round(time.monotonic() - began, 1)
    after = fingerprint()
    same = {t for t in before if before[t] != after.get(t)}
    with client(stolen["key"]) as http:
        refused = ask(http, "GET", "/capabilities").status_code
    gone = ask(c.manager, "GET", f"/verify/{lost[0]}/status").status_code
    c.mission()
    return bool(
        good
        and broken
        and done
        and same == {"api_keys"}
        and refused == 401
        and gone == 404
        and c.kept()
    ), {
        "restore_s": seconds,
        "tables_compared": len(before),
        "tables_changed": sorted(same),
        "revoked_key_answer": refused,
        "message": text.strip().splitlines()[-3:],
    }


def machine_lost(c, identity):
    """Everything but the backup folder and the offline key disappears, passwords included."""
    c.mission()
    good, _ = run_pilot("backup")
    before, name = fingerprint(), latest()
    keys = max(p.name for p in pilot.BACKUPS.glob("signing-keys-*.tar.age"))
    began = time.monotonic()
    pilot.compose("down", "-v", "--remove-orphans")
    settings = pilot.SETTINGS.read_text()
    for path in [*pilot.SECRETS.iterdir(), *pilot.GENERATED.iterdir()]:
        path.chmod(0o600)
        path.unlink()
    pilot.SECRETS.rmdir()
    pilot.GENERATED.rmdir()
    kept = pilot.BACKUPS.rename(pilot.STATE / "from-elsewhere")
    first, _ = run_pilot("init")
    pilot.write(pilot.SETTINGS, settings, 0o600)
    for item in kept.iterdir():
        item.rename(pilot.BACKUPS / item.name)
    started, _ = run_pilot("up")
    restored, _ = run_pilot("restore", name, "--identity", identity)
    imported, _ = run_pilot("import-keys", keys, "--identity", identity)
    seconds = round(time.monotonic() - began, 1)
    changed = sorted(t for t, v in fingerprint().items() if before[t] != v)
    global CA
    CA = pilot.output("exec", "-T", "proxy", "cat", "/data/caddy/pki/authorities/local/root.crt")
    old = c.manager, c.observer
    c.manager, c.observer = (client(x.headers["X-API-Key"]) for x in old)
    valid = all(c.valid(*pair) for pair in c.accepted[-3:])
    c.mission()
    return all((good, first, started, restored, imported, not changed, valid, c.kept())), {
        "total_s": seconds,
        "tables_compared": len(before),
        "tables_changed": changed,
        "old_certificates_valid": valid,
    }


DRILLS = [
    worker_killed,
    api_restarted,
    database_crashed,
    passwords_rotated,
    signing_rotated,
    quota_reached,
    backup_broken,
    database_down,
    mistake_undone,
    machine_lost,
]


def main():
    if len(sys.argv) < 3 or sys.argv[1] != "--yes-destroy":
        raise SystemExit(__doc__)
    identity, out, chosen = sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None, sys.argv[4:]
    customer, report = Customer(), {}
    for drill in DRILLS:
        if chosen and drill.__name__ not in chosen:
            continue
        began = time.monotonic()
        good, facts = drill(customer, identity)
        report[drill.__name__] = {
            "ok": bool(good),
            "seconds": round(time.monotonic() - began),
            **facts,
        }
        print("OK  " if good else "FAIL", drill.__name__, json.dumps(facts), flush=True)
        if out:
            Path(out).write_text(json.dumps(report, indent=1) + "\n", newline="\n")
    return not all(r["ok"] for r in report.values())


if __name__ == "__main__":
    sys.exit(main())
