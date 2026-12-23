"""Three AIS nodes in separate processes and databases exchanging signed knowledge.

Protocol, fixed before the first run. Topology a - b - c: c never talks to a.
- H1: an update on a reaches c in 2 rounds of anti-entropy, with identical heads everywhere.
- H2: during a partition of b, c stops using a statement retracted on a no later than
  max_silence after the last entry it received. The naive cache (statement TTL only) keeps it.
- H3: an issuer showing different histories to a and c is blocked on every node holding both
  histories, and an honest issuer is never blocked.
- H4: an idle round costs one heads request per side, whatever the length of the logs.
- Overhead reported: signing, verification, storage, resolution, compared with the same facts in
  a Python dictionary (lower bound of any central registry, no durability).
First run (federation-t94-run1-failed.json): H3 failed on a, which shared the history kept by b
and never received the proof b held. `pull` now carries proofs. Criteria are unchanged.
Loopback only: no wide area latency, no independent operators.

Run: PYTHONPATH=sdk/python TEST_ADMIN_DATABASE_URL=... TEST_DATABASE_URL=... python -m research.program.federation_t94 [out]
Creates and drops the databases ais_fed_{a,b,c}_test on that cluster.
"""

import json
import os
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter, sleep, time_ns

import httpx
import psycopg
from ais_client import Client
from ais_client.federation import Issuer, entry_hash, pull, verify_entry
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from psycopg import sql
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
FACTS, SILENCE, SAMPLES = 1000, 4, 200
SERVER = """
import socket, uvicorn
from alembic import command
from alembic.config import Config
command.upgrade(Config("alembic.ini"), "head")
from backend.core import issue
from backend.main import app
listener = socket.socket()
listener.bind(("127.0.0.1", 0))
key = issue("node", "manager", ("knowledge",))[1]
print("READY", key, listener.getsockname()[1], flush=True)
uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error")).run([listener])
"""


class Node:
    def __init__(self, name, url):
        self.name = name
        self.process = subprocess.Popen(
            [sys.executable, "-c", SERVER],
            env=os.environ | {"DATABASE_URL": url, "PYTHONPATH": str(ROOT)},
            cwd=ROOT,
            stdout=subprocess.PIPE,
            text=True,
        )
        for line in self.process.stdout:
            if line.startswith("READY"):
                _, key, port = line.split()
                break
        else:
            raise RuntimeError("node did not start")
        self.url = f"http://127.0.0.1:{port}"
        self.requests = self.bytes = 0
        self.client = Client(self.url, key, timeout=60)
        self.client._http.event_hooks["response"].append(self.count)
        for _ in range(300):
            try:
                if httpx.get(self.url + "/v1/health", timeout=1).status_code < 500:
                    break
            except httpx.TransportError:
                pass
            sleep(0.05)
        self.fed = self.client.federation

    def count(self, response):
        self.requests += 1
        self.bytes += len(response.read())

    def stop(self):
        self.client._http.close()
        self.process.terminate()
        self.process.wait(10)


def ms(samples):
    return {
        "p50_ms": round(median(samples) * 1000, 3),
        "p95_ms": round(quantiles(samples, n=20)[18] * 1000, 3),
        "samples": len(samples),
    }


def timed(fn, times):
    out = []
    for i in range(times):
        start = perf_counter()
        fn(i)
        out.append(perf_counter() - start)
    return ms(out)


def content(i, v=0):
    return sha256(f"{i}/{v}".encode()).hexdigest()


def claim(who, subject, digest):
    return who.claim(subject, digest, schema="v1", license="CC0-1.0", ttl_seconds=3600)


def heads(node):
    return {h["issuer"]: (h["head_seq"], h["head_hash"]) for h in node.fed.heads()["heads"]}


def scenario(a, b, c):
    honest, liar_key = Issuer(Ed25519PrivateKey.generate()), Ed25519PrivateKey.generate()
    quick = Issuer(Ed25519PrivateKey.generate())
    for node in (a, b, c):
        for key, prefix, silence in (
            (honest.root_key, "facts/", 3600),
            (Issuer(liar_key).root_key, "liar/", 3600),
            (quick.root_key, "quick/", SILENCE),
        ):
            node.fed.trust(
                {"public_key": key, "namespaces": [prefix], "max_silence_seconds": silence}
            )
    out = {}

    entries = []
    out["sign"] = timed(lambda i: entries.append(claim(honest, f"facts/{i}", content(i))), FACTS)
    out["verify_offline"] = timed(lambda i: verify_entry(entries[i], honest.root_key), SAMPLES)
    start = perf_counter()
    for i in range(0, FACTS, 100):
        assert a.fed.append(entries[i : i + 100])["accepted"] == 100
    out["store_entries_per_s"] = round(FACTS / (perf_counter() - start))
    start = perf_counter()
    first, second = pull(b.fed, a.fed), pull(c.fed, b.fed)
    out["replicate_two_hops_s"] = round(perf_counter() - start, 3)
    h1 = first["imported"] == second["imported"] == FACTS and heads(a) == heads(b) == heads(c)

    answers = []
    out["resolve"] = timed(lambda i: answers.append(c.fed.resolve(f"facts/{i}")), SAMPLES)
    h1 = h1 and all(x["content_sha256"] == content(i) for i, x in enumerate(answers))
    table = {f"facts/{i}": content(i) for i in range(FACTS)}
    out["dictionary_lower_bound"] = timed(lambda i: table[f"facts/{i}"], SAMPLES)

    before = b.requests, a.requests, b.bytes + a.bytes
    pull(b.fed, a.fed)
    idle = b.requests - before[0], a.requests - before[1]
    out["idle_round"] = {"requests": sum(idle), "bytes": b.bytes + a.bytes - before[2]}

    # Partition: c keeps the last state it received while a learns of a retraction.
    statement = claim(quick, "quick/x", content("x"))
    a.fed.append([statement])
    pull(b.fed, a.fed)
    pull(c.fed, b.fed)
    received = time_ns() // 1000
    assert c.fed.resolve("quick/x")["status"] == "agreed"
    a.fed.append([quick.retract(entry_hash(statement), "wrong")])
    on_source = a.fed.resolve("quick/x")["status"]
    stopped = None
    while stopped is None and time_ns() // 1000 < received + 3 * SILENCE * 10**6:
        if c.fed.resolve("quick/x")["status"] != "agreed":
            stopped = (time_ns() // 1000 - statement["at_us"]) / 10**6
        sleep(0.05)
    out["partition"] = {
        "max_silence_s": SILENCE,
        "stopped_using_after_s": stopped,
        "naive_ttl_would_keep_it_for_s": 3600,
        "source_after_retraction": on_source,
    }
    pull(b.fed, a.fed)
    pull(c.fed, b.fed)
    state = c.fed.resolve("quick/x")["statements"][0]["state"]
    out["partition"]["after_healing"] = state
    h2 = (
        on_source == "unresolved"
        and stopped is not None
        and stopped <= SILENCE + 0.5
        and state == "retracted"
    )

    # Equivocation: a and c receive different first entries of the same issuer.
    front, back = Issuer(liar_key), Issuer(liar_key)
    a.fed.append([claim(front, "liar/x", content("yes"))])
    c.fed.append([claim(back, "liar/x", content("no"))])
    undetected = [n.fed.resolve("liar/x")["status"] for n in (a, c)]
    pull(b.fed, a.fed)
    pull(b.fed, c.fed)
    pull(c.fed, b.fed)
    pull(a.fed, b.fed)
    states = {n.name: {h["issuer"]: h["state"] for h in n.fed.heads()["heads"]} for n in (a, b, c)}
    out["equivocation"] = {
        "before_exchange": undetected,
        "liar": {n: s[front.id] for n, s in states.items()},
        "honest": {n: s[honest.id] for n, s in states.items()},
    }
    blocked = set(out["equivocation"]["liar"].values()) == {"equivocated"}
    h3 = blocked and set(out["equivocation"]["honest"].values()) == {"active"}

    # Eight writers replay the same batches on one node: nothing is stored twice.
    more = [claim(honest, f"facts/{i}", content(i, 1)) for i in range(100)]
    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda _: a.fed.append(more), range(8)))
    out["concurrent_replay_accepted"] = sum(r["accepted"] for r in replies)
    verdicts = {
        "H1_convergence": h1,
        "H2_bounded_staleness": h2,
        "H3_equivocation": h3,
        "H4_idle_cost": out["idle_round"]["requests"] == 2,
    }
    return verdicts, out


def main():
    admin = make_url(os.environ["TEST_ADMIN_DATABASE_URL"])
    user = make_url(os.environ["TEST_DATABASE_URL"])
    if admin.host not in ("127.0.0.1", "localhost"):
        raise SystemExit("loopback cluster required")
    dsn = admin.set(drivername="postgresql", database="postgres")
    names, nodes = [f"ais_fed_{x}_test" for x in "abc"], []
    with psycopg.connect(dsn.render_as_string(hide_password=False), autocommit=True) as conn:

        def drop(name):
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )

        try:
            for name in names:
                drop(name)
                conn.execute(
                    sql.SQL("CREATE DATABASE {} OWNER {}").format(
                        sql.Identifier(name), sql.Identifier(user.username)
                    )
                )
            urls = [user.set(database=n).render_as_string(hide_password=False) for n in names]
            with ThreadPoolExecutor(3) as pool:
                nodes = list(pool.map(Node, "abc", urls))
            verdicts, measures = scenario(*nodes)
        finally:
            for node in nodes:
                node.stop()
            for name in names:
                drop(name)
    return {
        "lot": "T94",
        "kind": "three_local_processes_not_independent_operators",
        "python": platform.python_version(),
        "facts": FACTS,
        "verdicts": verdicts,
        "measures": measures,
    }


if __name__ == "__main__":
    result = json.dumps(main(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(result + "\n", encoding="utf-8", newline="\n")
    print(result)
