"""T75 pilot gate: fresh install and T74 upgrade from ZIPs only, outside the checkout.

Run: python -m scripts.t75_pilot --work DIR --server dist/t75/ais-v6-server.zip
         --client dist/t75/ais-v6-client.zip --t74-server dist/t74-final/ais-v6-server.zip
         --t74-client dist/t74-final/ais-v6-client.zip

Each phase runs the extracted code with its own interpreter, an empty PYTHONPATH except
the extracted tree, a working directory outside the checkout, a dedicated PostgreSQL
cluster and a restricted runtime role. Dependencies come from the frozen uv.lock, offline.
Any failed check exits non-zero: the pilot is blocked.
"""

import argparse
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PG_BIN = ROOT / ".local/pg/node_modules/@embedded-postgres/windows-x64/native/bin"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CHECKS: list[dict] = []


def check(name, ok, detail=None):
    CHECKS.append({"check": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name, "" if detail is None else detail, flush=True)
    return ok


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run(cmd, log, **kw):
    with open(log, "ab") as out:
        out.write(("\n$ " + " ".join(map(str, cmd)) + "\n").encode())
        out.flush()
        return subprocess.run(
            list(map(str, cmd)),
            stdout=out,
            stderr=subprocess.STDOUT,
            check=True,
            creationflags=NO_WINDOW,
            **kw,
        )


def capture(cmd, **kw):
    done = subprocess.run(
        list(map(str, cmd)),
        capture_output=True,
        text=True,
        check=False,
        creationflags=NO_WINDOW,
        **kw,
    )
    if done.returncode:
        raise RuntimeError(f"exit {done.returncode}: {done.stderr[-1500:]}")
    return done.stdout


class Cluster:
    """Disposable PostgreSQL. Admin creates an owner per database and a runtime login."""

    def __init__(self, work):
        self.data, self.port = work / "pg", free_port()
        self.pw = secrets.token_hex(24)
        self.log = work / "logs/postgres.log"

    def start(self):
        pwfile = self.data.parent / "pgpw"
        pwfile.write_text(self.pw)
        run(
            [
                PG_BIN / "initdb.exe",
                "-D",
                self.data,
                "-U",
                "admin",
                "--encoding=UTF8",
                "--locale=C",
                "--auth=scram-sha-256",
                "--pwfile=" + str(pwfile),
            ],
            self.log,
        )
        pwfile.unlink()
        run(
            [
                PG_BIN / "pg_ctl.exe",
                "-D",
                self.data,
                "-l",
                self.log,
                "-o",
                f"-h 127.0.0.1 -p {self.port}",
                "-w",
                "start",
            ],
            self.data.parent / "logs/pgctl.log",
        )

    def stop(self):
        run(
            [PG_BIN / "pg_ctl.exe", "-D", self.data, "-m", "fast", "-w", "stop"],
            self.data.parent / "logs/pgctl.log",
        )

    def url(self, user, password, db, driver="postgresql"):
        return f"{driver}://{user}:{password}@127.0.0.1:{self.port}/{db}"

    def database(self, name):
        import psycopg
        from psycopg import sql

        owner, runtime = name + "_owner", name + "_runtime"
        creds = {owner: secrets.token_hex(16), runtime: secrets.token_hex(16)}
        with psycopg.connect(self.url("admin", self.pw, "postgres"), autocommit=True) as c:
            c.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS").format(
                    sql.Identifier(owner), sql.Literal(creds[owner])
                )
            )
            c.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS NOINHERIT "
                    "NOCREATEDB NOCREATEROLE NOREPLICATION"
                ).format(sql.Identifier(runtime), sql.Literal(creds[runtime]))
            )
            c.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(name), sql.Identifier(owner)
                )
            )
        with psycopg.connect(self.url("admin", self.pw, name), autocommit=True) as c:
            c.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
            c.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(runtime)))
            c.execute(sql.SQL("GRANT ALL ON SCHEMA public TO {}").format(sql.Identifier(owner)))
        return (
            self.url(owner, creds[owner], name, "postgresql+psycopg"),
            self.url(runtime, creds[runtime], name, "postgresql+psycopg"),
            runtime,
        )


class Install:
    """One extracted server ZIP with its own interpreter built from its frozen lock."""

    def __init__(self, work, label, server_zip, client_zip):
        self.label, self.work = label, work
        self.root = work / label
        self.server, self.client = self.root / "server", self.root / "client"
        self.venv = self.root / "venv"
        self.log = work / "logs" / (label + ".log")
        for zpath, dest in ((server_zip, self.server), (client_zip, self.client)):
            dest.mkdir(parents=True)
            with zipfile.ZipFile(zpath) as z:
                z.extractall(dest)
        env = os.environ | {"UV_PROJECT_ENVIRONMENT": str(self.venv)}
        env.pop("VIRTUAL_ENV", None)
        run(
            [
                "uv",
                "sync",
                "--frozen",
                "--no-dev",
                "--offline",
                "--no-install-project",
                "--python",
                "3.13",
            ],
            self.log,
            cwd=self.server,
            env=env,
        )
        self.python = self.venv / "Scripts/python.exe"
        # The client is a separate installation of the SDK shipped in the client ZIP.
        self.cvenv = self.root / "client-venv"
        run(["uv", "venv", "--python", "3.13", self.cvenv], self.log, env=env)
        self.cpython = self.cvenv / "Scripts/python.exe"
        # No build backend offline: pin the client's only runtime dependency from the
        # shipped lock and load the SDK sources from the extracted client ZIP.
        import tomllib

        lock = tomllib.loads((self.client / "uv.lock").read_text(encoding="utf-8"))
        httpx_version = next(p["version"] for p in lock["package"] if p["name"] == "httpx")
        run(
            [
                "uv",
                "pip",
                "install",
                "--offline",
                "--python",
                self.cpython,
                "httpx==" + httpx_version,
            ],
            self.log,
            env=env,
        )

        self.client_bom = capture(["uv", "pip", "freeze", "--python", self.cpython])
        self.bom = capture(["uv", "pip", "freeze", "--python", self.python])

    def env(self, url, client=False):
        """Minimal environment. The client never receives database credentials."""
        env = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "PATH", "TEMP", "TMP")}
        env |= {"PYTHONSAFEPATH": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        if client:
            return env | {"PYTHONPATH": str(self.client / "sdk/python")}
        return env | {"DATABASE_URL": url, "PYTHONPATH": str(self.server)}

    def py(self, code, url, client=False, **kw):
        return capture(
            [self.cpython if client else self.python, "-c", code],
            cwd=self.client if client else self.server,
            env=self.env(url, client),
            **kw,
        )

    def provenance(self, url):
        """Where the server code and the client SDK are imported from."""
        server = self.py("import backend; print(backend.__file__)", url).strip()
        client = self.py("import ais_client; print(ais_client.__file__)", url, client=True).strip()
        return server, client

    def migrate(self, owner, runtime_role):
        code = (
            "from alembic import command; from alembic.config import Config;"
            "command.upgrade(Config('alembic.ini'),'head');"
            f"from backend.admin import run; print(run(['grant-runtime',{runtime_role!r}]))"
        )
        return self.py(code, owner)

    def issue(self, owner, org, roles):
        code = (
            "import json; from backend.core import issue;"
            f"print(json.dumps({{k: issue({org!r}, r, m) for k, (r, m) in {roles!r}.items()}}))"
        )
        return json.loads(self.py(code, owner).strip().splitlines()[-1])


class Server:
    def __init__(self, install, runtime_url):
        self.install, self.url, self.port, self.proc = install, runtime_url, free_port(), None
        self.base = f"http://127.0.0.1:{self.port}"

    def start(self):
        import httpx

        log = open(self.install.log, "ab")  # noqa: SIM115 - owned by the server process
        self.proc = subprocess.Popen(
            [
                self.install.python,
                "-m",
                "uvicorn",
                "backend.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--no-access-log",
            ],
            cwd=self.install.server,
            env=self.install.env(self.url),
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=NO_WINDOW,
        )
        for _ in range(300):
            try:
                if httpx.get(self.base + "/v1/ready", timeout=1).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            if self.proc.poll() is not None:
                raise RuntimeError("server exited")
            time.sleep(0.1)
        raise RuntimeError("server not ready")

    def stop(self):
        self.proc.terminate()
        self.proc.wait(30)


LEGACY = """
import json, sys
from ais_client import Client
c = json.loads(sys.stdin.read())
m, o = Client(c["base"], c["manager"]), Client(c["base"], c["observer"])
spec = {"request_id": "t74-legacy", "model_revision": "m1", "capability": "c",
        "protocol_sha256": "a" * 64, "observer": c["observer_id"], "target_ppm": 500000,
        "ttl_seconds": 86400, "items": {"x": None, "y": 5}}
out = {"session": m.pulse.register_session(spec)}
sid = out["session"]["id"]
if c.get("record"):
    out["receipt"] = o.pulse.record_verified_outcome(sid, {"event_id": "e1", "item": "x",
        "previous_revision": 0, "outcome": "success", "evidence_sha256": "b" * 64})
st = m.pulse.capability_status(sid)
out["status"] = {k: st[k] for k in ("success_min", "success_max", "counts", "cohort_target", "seq")}
out["history"] = m.pulse.capability_history(sid)["events"]
print(json.dumps(out))
"""

TS_SCENARIO = r"""
import {Client} from "./sdk/typescript/dist/index.js";
import {createHash} from "node:crypto";
const c = JSON.parse(process.argv[2]);
const h = (...p) => createHash("sha256").update(p.join("/")).digest("hex");
const vman = new Client(c.base, c.keys.vman[1]), vobs = new Client(c.base, c.keys.vobs[1]);
const pman = new Client(c.base, c.keys.pman[1]), pobs = new Client(c.base, c.keys.pobs[1]);
let runs = 0;
async function mission(unit, status) {
  runs++;
  const job = await vman.verify.prepare({request_id: `${unit}-${runs}`, observer: c.keys.vobs[0],
    revision: c.commit, criterion_sha256: c.rule, criteria_items: [unit]});
  await vobs.verify.observe({scope: job.scope, job_id: job.id, event_id: h("ev", job.id),
    data: {items: [{item: unit, status, sha256: h(unit, runs, c.channel)}]}});
  await vman.verify.finalize(job.id);
  return job.id;
}
const pick = s => ({success_min: s.success_min, success_max: s.success_max,
  counts: s.counts, cohort_target: s.cohort_target});
const units = ["u0", "u1", "u2", "u3", "u4"];
const jobs = {u0: await mission("u0","success"), u1: await mission("u1","success"),
  u2: await mission("u2","success"), u3: await mission("u3","failed")};
const sid = (await pman.pulse.registerSession({request_id: "pilot", model_revision: "m1",
  capability: "tests-pass", protocol_sha256: "a".repeat(64), observer: c.keys.pobs[0],
  target_ppm: 600000, ttl_seconds: 86400, items: Object.fromEntries(units.map(u => [u, 1])),
  verify: {revision: c.commit, criterion_sha256: c.rule}})).id;
const receipts = {};
for (const [u, j] of Object.entries(jobs))
  receipts[u] = await pobs.pulse.recordVerifiedOutcome(sid, {event_id: "p-" + u, item: u,
    previous_revision: 0, verify_job: j});
const snaps = [pick(await pman.pulse.capabilityStatus(sid))];
await vman.verify.revoke(jobs.u0, "pilot-revocation");
snaps.push(pick(await pman.pulse.capabilityStatus(sid)));
const rerun = await mission("u0", "failed");
await pobs.pulse.recordVerifiedOutcome(sid, {event_id: "p-u0-fix", item: "u0",
  previous_revision: 1, verify_job: rerun});
snaps.push(pick(await pman.pulse.capabilityStatus(sid)));
const kinds = (await pman.pulse.capabilityHistory(sid)).events.map(e => e.kind);
console.log(JSON.stringify({sid, receipt: receipts.u0, snaps, kinds}));
"""

TS_AFTER = r"""
import {Client} from "./sdk/typescript/dist/index.js";
const c = JSON.parse(process.argv[2]);
const pman = new Client(c.base, c.keys.pman[1]), pobs = new Client(c.base, c.keys.pobs[1]);
const ev = {event_id: c.receipt.event_id, item: c.receipt.item, previous_revision: 0,
  verify_job: c.receipt.verify_job};
const replays = [await pobs.pulse.recordVerifiedOutcome(c.sid, ev),
  await pobs.pulse.recordVerifiedOutcome(c.sid, ev)];
const s = await pman.pulse.capabilityStatus(c.sid);
const kinds = (await pman.pulse.capabilityHistory(c.sid)).events.map(e => e.kind);
console.log(JSON.stringify({replays, snap: {success_min: s.success_min, success_max: s.success_max,
  counts: s.counts, cohort_target: s.cohort_target}, kinds}));
"""

MCP_CLIENT = r"""
import json, os, subprocess, sys
from hashlib import sha256
from ais_client import Client
c = json.loads(sys.stdin.read())
h = lambda *p: sha256("/".join(map(str, p)).encode()).hexdigest()

class MCP:
    def __init__(self, key):
        env = dict(os.environ, AIS_API_URL=c["base"], AIS_API_KEY=key)
        self.p = subprocess.Popen([sys.executable, "-m", "ais_client.mcp"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True, env=env)
        self.n = 0
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "pilot", "version": "1"}})
    def rpc(self, method, params):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method,
                                       "params": params}) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())
    def tool(self, name, args):
        out = self.rpc("tools/call", {"name": name, "arguments": args})["result"]
        if out.get("isError"):
            raise RuntimeError(name + " " + json.dumps(out)[:400])
        return out["structuredContent"]
    def close(self):
        self.p.stdin.close(); self.p.wait(10)
"""

MCP_SCENARIO = (
    MCP_CLIENT
    + r"""
k = c["keys"]
vman, vobs, pman, pobs = (MCP(k[x][1]) for x in ("vman", "vobs", "pman", "pobs"))
revoker = Client(c["base"], k["vman"][1])  # revocation stays API/SDK only
runs = 0
def mission(unit, status):
    global runs
    runs += 1
    job = vman.tool("ais_verify_prepare", {"request_id": f"{unit}-{runs}", "observer": k["vobs"][0],
        "revision": c["commit"], "criterion_sha256": c["rule"], "criteria_items": [unit]})
    vobs.tool("ais_verify_observe", {"event": {"scope": job["scope"], "job_id": job["id"],
        "event_id": h("ev", job["id"]),
        "data": {"items": [{"item": unit, "status": status, "sha256": h(unit, runs, c["channel"])}]}}})
    vman.tool("ais_verify_finalize", {"job_id": job["id"]})
    return job["id"]
pick = lambda s: {x: s[x] for x in ("success_min", "success_max", "counts", "cohort_target")}
mode = c["mode"]
if mode == "scenario":
    jobs = {"u0": mission("u0", "success"), "u1": mission("u1", "success"),
            "u2": mission("u2", "success"), "u3": mission("u3", "failed")}
    sid = pman.tool("ais_audit_pulse_register_session", {"request_id": "pilot",
        "model_revision": "m1", "capability": "tests-pass", "protocol_sha256": "a" * 64,
        "observer": k["pobs"][0], "target_ppm": 600000, "ttl_seconds": 86400,
        "items": {u: 1 for u in ("u0", "u1", "u2", "u3", "u4")},
        "verify": {"revision": c["commit"], "criterion_sha256": c["rule"]}})["id"]
    receipts = {u: pobs.tool("ais_audit_pulse_record_verified_outcome", {"session_id": sid,
        "event": {"event_id": "p-" + u, "item": u, "previous_revision": 0, "verify_job": j}})
        for u, j in jobs.items()}
    status = lambda: pick(pman.tool("ais_audit_pulse_capability_status", {"session_id": sid}))
    snaps = [status()]
    revoker.verify.revoke(jobs["u0"], "pilot-revocation")
    snaps.append(status())
    rerun = mission("u0", "failed")
    pobs.tool("ais_audit_pulse_record_verified_outcome", {"session_id": sid, "event": {
        "event_id": "p-u0-fix", "item": "u0", "previous_revision": 1, "verify_job": rerun}})
    snaps.append(status())
    kinds = [e["kind"] for e in pman.tool("ais_audit_pulse_capability_history",
                                          {"session_id": sid})["events"]]
    out = {"sid": sid, "receipt": receipts["u0"], "snaps": snaps, "kinds": kinds}
else:
    r = c["receipt"]
    ev = {"event_id": r["event_id"], "item": r["item"], "previous_revision": 0,
          "verify_job": r["verify_job"]}
    replays = [pobs.tool("ais_audit_pulse_record_verified_outcome",
                         {"session_id": c["sid"], "event": ev}) for _ in range(2)]
    snap = pick(pman.tool("ais_audit_pulse_capability_status", {"session_id": c["sid"]}))
    kinds = [e["kind"] for e in pman.tool("ais_audit_pulse_capability_history",
                                          {"session_id": c["sid"]})["events"]]
    out = {"replays": replays, "snap": snap, "kinds": kinds}
for m in (vman, vobs, pman, pobs):
    m.close()
print(json.dumps(out))
"""
)

EXPECTED = [
    {
        "success_min": 3,
        "success_max": 4,
        "counts": {"success": 3, "failure": 1, "overdue": 1},
        "cohort_target": "met",
    },
    {
        "success_min": 2,
        "success_max": 4,
        "counts": {"success": 2, "failure": 1, "overdue": 1, "revoked": 1},
        "cohort_target": "indeterminate",
    },
    {
        "success_min": 2,
        "success_max": 3,
        "counts": {"success": 2, "failure": 2, "overdue": 1},
        "cohort_target": "indeterminate",
    },
]
KINDS = ["arrival"] * 4 + ["revocation", "correction"]


TS_SIGNAL = r"""
import {Client} from "./sdk/typescript/dist/index.js";
const c = JSON.parse(process.argv[2]);
const owner = new Client(c.base, c.keys.owner[1]), pub = new Client(c.base, c.keys.pub[1]);
const consumer = new Client(c.base, c.keys.consumer[1]);
const claims = {deliver: {supports: [["stock"]], excludes: ["recall"]}, buy: {supports: [["deliver"]]}};
const at = new Date(Date.now() - 5000).toISOString();
const fact = (event_id, fact, version, present, previous_version = null) => ({event_id, fact,
  version, previous_version, observed_at: at, ttl_seconds: 86400, present, coverage_complete: true});
async function sync() {
  const page = await consumer.signal.changes(c.feed ?? feed);
  const last = page.next;
  const r = await consumer.signal.recheck(c.feed ?? feed, claims, last);
  if (last > page.cursor) await consumer.signal.ack(c.feed ?? feed, last);
  return {delivered: page.events.length, seq: last, buy: r.claims.buy};
}
let feed;
if (c.phase === "a") {
  feed = (await owner.signal.registerFeed({request_id: "pilot", publisher: c.keys.pub[0]})).id;
  await pub.signal.publish(feed, fact("s1", "stock", "v1", true));
  await pub.signal.publish(feed, fact("r1", "recall", "v1", false));
  console.log(JSON.stringify({feed, first: await sync()}));
} else {
  const cursor = (await consumer.signal.cursor(c.feed)).cursor;
  await pub.signal.publish(c.feed, fact("s2", "stock", "v2", false, "v1"));
  const resumed = await sync();
  const idle = await sync();
  console.log(JSON.stringify({cursor, resumed, idle}));
}
"""

MCP_SIGNAL = r"""
import json, sys
from datetime import UTC, datetime, timedelta
exec(open(sys.argv[1], encoding="utf-8").read().split("k = c[")[0])  # reuse the MCP helper
k = c["keys"]
owner, pub, consumer = (MCP(k[x][1]) for x in ("owner", "pub", "consumer"))
claims = {"deliver": {"supports": [["stock"]], "excludes": ["recall"]},
          "buy": {"supports": [["deliver"]]}}
at = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
def fact(eid, name, version, present, prev=None):
    return {"event_id": eid, "fact": name, "version": version, "previous_version": prev,
            "observed_at": at, "ttl_seconds": 86400, "present": present, "coverage_complete": True}
def publish(feed, f):
    return pub.tool("ais_audit_signal_publish", {"feed": feed, "publication": f})
def sync(feed):
    page = consumer.tool("ais_audit_signal_changes", {"feed": feed})
    r = consumer.tool("ais_audit_signal_recheck", {"feed": feed, "claims": claims,
                                                    "at_seq": page["next"]})
    if page["next"] > page["cursor"]:
        consumer.tool("ais_audit_signal_ack", {"feed": feed, "cursor": page["next"]})
    return {"delivered": len(page["events"]), "seq": page["next"], "buy": r["claims"]["buy"]}
if c["phase"] == "a":
    feed = owner.tool("ais_audit_signal_register_feed", {"request_id": "pilot",
                                                         "publisher": k["pub"][0]})["id"]
    publish(feed, fact("s1", "stock", "v1", True))
    publish(feed, fact("r1", "recall", "v1", False))
    out = {"feed": feed, "first": sync(feed)}
else:
    feed = c["feed"]
    cursor = consumer.tool("ais_audit_signal_cursor", {"feed": feed})["cursor"]
    publish(feed, fact("s2", "stock", "v2", False, "v1"))
    out = {"cursor": cursor, "resumed": sync(feed), "idle": sync(feed)}
for m in (owner, pub, consumer):
    m.close()
print(json.dumps(out))
"""

SIGNAL_A = {"delivered": 2, "seq": 2, "buy": "supported"}
SIGNAL_B = {
    "cursor": 2,
    "resumed": {"delivered": 1, "seq": 3, "buy": "contradicted"},
    "idle": {"delivered": 0, "seq": 3, "buy": "contradicted"},
}


def signal_check(install, server, owner, label):
    """Signal -> Recheck through TypeScript and MCP; the consumer resumes after a restart."""
    helper = install.client / "pilot-mcp-helper.py"
    helper.write_text(MCP_SCENARIO, encoding="utf-8")
    script = install.client / "pilot-mcp-signal.py"
    script.write_text(MCP_SIGNAL, encoding="utf-8")
    signal_roles = {
        "owner": ("manager", ["audit"]),
        "consumer": ("manager", ["audit"]),
        "pub": ("observer", ["audit"]),
    }
    runs = {}
    for channel in ("typescript", "mcp"):
        keys = install.issue(owner, f"{label}-signal-{channel}", signal_roles)
        cfg = {"base": server.base, "keys": keys, "phase": "a"}
        if channel == "typescript":
            out = node(install, TS_SIGNAL, cfg)
        else:
            out = json.loads(
                capture(
                    [install.cpython, script, helper],
                    cwd=install.client,
                    env=install.env(None, client=True),
                    input=json.dumps(cfg),
                )
                .strip()
                .splitlines()[-1]
            )
        check(f"{label}: {channel} Signal first conclusion", out["first"] == SIGNAL_A, out["first"])
        runs[channel] = (cfg, out["feed"])
    server.stop()
    server.start()
    outs = {}
    for channel, (cfg, feed) in runs.items():
        cfg = cfg | {"phase": "b", "feed": feed}
        if channel == "typescript":
            out = node(install, TS_SIGNAL, cfg)
        else:
            out = json.loads(
                capture(
                    [install.cpython, script, helper],
                    cwd=install.client,
                    env=install.env(None, client=True),
                    input=json.dumps(cfg),
                )
                .strip()
                .splitlines()[-1]
            )
        check(
            f"{label}: {channel} Signal resumes on persistent cursor and revises",
            out == SIGNAL_B,
            out,
        )
        outs[channel] = out
    check(f"{label}: Signal HTTP/MCP parity", outs["typescript"] == outs["mcp"])
    return outs


def roles():
    return {
        "vman": ("manager", ["verify"]),
        "vobs": ("observer", ["verify"]),
        "pman": ("manager", ["audit"]),
        "pobs": ("observer", ["audit", "verify"]),
    }


def build_ts(install):
    ts = install.client / "sdk/typescript"
    env = os.environ | {"npm_config_offline": "true"}
    run(
        ["npm.cmd" if os.name == "nt" else "npm", "ci", "--offline", "--no-audit", "--no-fund"],
        install.log,
        cwd=ts,
        env=env,
    )
    run(["npm.cmd" if os.name == "nt" else "npm", "run", "build"], install.log, cwd=ts, env=env)
    return capture(["node", str(ts / "node_modules/typescript/bin/tsc"), "--version"]).strip()


def node(install, script, cfg):
    path = install.client / ("pilot-" + hashlib.sha256(script.encode()).hexdigest()[:8] + ".mjs")
    path.write_text(script, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "PATH", "TEMP", "TMP")}
    out = capture(["node", path, json.dumps(cfg)], cwd=install.client, env=env)
    return json.loads(out.strip().splitlines()[-1])


def mcp(install, cfg, url):
    out = install.py(MCP_SCENARIO, url, client=True, input=json.dumps(cfg))
    return json.loads(out.strip().splitlines()[-1])


def verify_pulse(install, server, owner, label):
    """Same scenario through the TypeScript SDK and through MCP, then restart and replay."""
    results = {}
    for channel in ("typescript", "mcp"):
        keys = install.issue(owner, f"{label}-{channel}", roles())
        cfg = {
            "base": server.base,
            "keys": keys,
            "commit": "c0ffee1",
            "rule": "7" * 64,
            "channel": channel,
            "mode": "scenario",
        }
        out = (
            node(install, TS_SCENARIO, cfg) if channel == "typescript" else mcp(install, cfg, owner)
        )
        check(f"{label}: {channel} Verify->Pulse counts", out["snaps"] == EXPECTED, out["snaps"])
        check(f"{label}: {channel} journal kinds", out["kinds"] == KINDS, out["kinds"])
        results[channel] = (cfg, out)
    check(
        f"{label}: HTTP/MCP parity", results["typescript"][1]["snaps"] == results["mcp"][1]["snaps"]
    )
    server.stop()
    server.start()
    for channel, (cfg, out) in results.items():
        cfg = cfg | {"mode": "after", "sid": out["sid"], "receipt": out["receipt"]}
        after = (
            node(install, TS_AFTER, cfg) if channel == "typescript" else mcp(install, cfg, owner)
        )
        check(
            f"{label}: {channel} replay after restart returns original receipt",
            after["replays"] == [out["receipt"]] * 2,
        )
        check(
            f"{label}: {channel} no re-credit after restart",
            after["snap"] == EXPECTED[-1],
            after["snap"],
        )
        check(f"{label}: {channel} journal unchanged by replays", after["kinds"] == KINDS)
    return {k: v[1] for k, v in results.items()}


def legacy(install, server, owner, keys, record):
    cfg = {
        "base": server.base,
        "manager": keys["m"][1],
        "observer": keys["o"][1],
        "observer_id": keys["o"][0],
        "record": record,
    }
    out = install.py(LEGACY, owner, client=True, input=json.dumps(cfg))
    return json.loads(out.strip().splitlines()[-1])


def main(*, extension=None):
    parser = argparse.ArgumentParser(description=extension.__doc__ if extension else __doc__)
    for name in ("work", "server", "client"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--baseline-server", "--t74-server", type=Path, required=True)
    parser.add_argument("--baseline-client", "--t74-client", type=Path, required=True)
    a = parser.parse_args()
    baseline, candidate = extension.versions if extension else ("T74", "T75")
    work = a.work.resolve()
    if work.exists() or work.is_relative_to(ROOT):
        raise SystemExit("work must be a new directory outside the checkout")
    (work / "logs").mkdir(parents=True)
    report = {
        "versions": {"baseline": baseline, "candidate": candidate},
        "artifacts": {
            str(p): sha(p) for p in (a.server, a.client, a.baseline_server, a.baseline_client)
        },
        "tools": {
            "python": sys.version.split()[0],
            "uv": capture(["uv", "--version"]).strip(),
            "node": capture(["node", "--version"]).strip(),
        },
    }
    cluster = Cluster(work)
    cluster.start()
    servers = []
    try:
        report["tools"]["postgres"] = capture([PG_BIN / "postgres.exe", "--version"]).strip()
        # Fresh T75 install.
        t75 = Install(work, candidate.lower() + "-fresh", a.server, a.client)
        owner, runtime, role = cluster.database("fresh")
        check("fresh: migration and runtime grants", "applied" in t75.migrate(owner, role))
        where = t75.provenance(owner)
        check(
            "fresh: server and client imported from extracted ZIPs, not the checkout",
            Path(where[0]).is_relative_to(t75.server)
            and Path(where[1]).is_relative_to(t75.client)
            and not any(Path(w).is_relative_to(ROOT) for w in where),
            where,
        )
        report["tools"]["tsc"] = build_ts(t75)
        server = Server(t75, runtime)
        servers.append(server)
        server.start()
        report["fresh"] = verify_pulse(t75, server, owner, "fresh")
        report["fresh_signal"] = signal_check(t75, server, owner, "fresh")
        if extension:
            report["fresh_extension"] = extension.validate(t75, server, owner, "fresh")
        server.stop()

        # T74 install, legacy data, then in-place upgrade to T75 on the same database.
        t74 = Install(work, baseline.lower(), a.baseline_server, a.baseline_client)
        owner, runtime, role = cluster.database("upgrade")
        check(f"upgrade: {baseline} migration", "applied" in t74.migrate(owner, role))
        old = Server(t74, runtime)
        servers.append(old)
        old.start()
        keys = t74.issue(
            owner, "legacy", {"m": ("manager", ["audit"]), "o": ("observer", ["audit"])}
        )
        before = legacy(t74, old, owner, keys, record=True)
        old_state = extension.prepare_upgrade(t74, old, owner) if extension else None
        old.stop()
        up = Install(work, candidate.lower() + "-upgrade", a.server, a.client)
        check(
            f"upgrade: {candidate} migration on {baseline} data",
            "applied" in up.migrate(owner, role),
        )
        build_ts(up)
        new = Server(up, runtime)
        servers.append(new)
        new.start()
        after = legacy(up, new, owner, keys, record=False)
        check(
            f"upgrade: {baseline} session replay keeps identity",
            after["session"] == before["session"],
        )
        check(
            f"upgrade: {baseline} status preserved",
            after["status"] == before["status"],
            after["status"],
        )
        check(f"upgrade: {baseline} journal preserved", after["history"] == before["history"])
        report["upgrade"] = {
            "before": before,
            "after": after,
            "verify_pulse": verify_pulse(up, new, owner, "upgrade"),
        }
        if extension:
            report["upgrade"]["extension"] = extension.validate(
                up, new, owner, "upgrade", old_state=old_state
            )
        new.stop()
        report["bom"] = {
            "t75_server": t75.bom.splitlines(),
            "t75_client": t75.client_bom.splitlines(),
            "t74_server": t74.bom.splitlines(),
            "t74_client": t74.client_bom.splitlines(),
        }
    except Exception as exc:  # noqa: BLE001 - any infrastructure failure blocks the pilot
        check("pilot completed", False, repr(exc)[:2000])
    finally:
        for s in servers:
            if s.proc and s.proc.poll() is None:
                s.stop()
        cluster.stop()
    report["checks"] = CHECKS
    report["blocked"] = not CHECKS or not all(c["ok"] for c in CHECKS)
    (work / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("PILOT", "BLOCKED" if report["blocked"] else "READY", work / "report.json")
    return 1 if report["blocked"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
