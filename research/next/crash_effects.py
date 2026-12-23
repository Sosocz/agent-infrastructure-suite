"""REAL crashes. Worker processes are killed by the operating system while they ask a PostgreSQL destination for one
effect through a network that delays and loses messages. Counts what the model only calls
reachable. The faults are injected on purpose at high rates: the frequencies below describe this harness, not a
production system. Zero duplicates here is evidence, the exhaustive model is the argument.

  AIS_PG_BIN=<folder of initdb and pg_ctl>  python research/next/crash_effects.py

Protocol, fixed before the first run. 96 effects per condition. For each effect the worker is killed twice at a random
time in its first 160 ms, then restarted until it stops by itself. The relay loses 10 % of the requests, delays the
others by up to 80 ms before they are applied, and loses 25 % of the responses. It finishes a request whose sender is
dead. Keys are kept 60 ms. Stale reads come from 120 ms ago. For versioned, another writer moves the version once.
"""

import http.client
import json
import os
import queue
import random
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

EFFECTS, PARALLEL = 96, 12
CONDITIONS = [
    ("replay", False),
    ("record_unknown", False),
    ("key", False),
    ("key_forever", False),
    ("lookup", False),
    ("expiring", False),
    ("expiring", True),
    ("versioned", False),
    ("versioned", True),
]


# --- worker: its own process, standard library only, killed at any time ------------------------------------------
def worker(port, trial, strategy, stale, ledger):
    def call(path, **body):
        link = http.client.HTTPConnection(
            "127.0.0.1", port, timeout=0.05 if path == "/apply" else 5
        )
        link.request(
            "POST", path, json.dumps(body | {"trial": trial, "strategy": strategy, "stale": stale})
        )
        return json.loads(link.getresponse().read())

    def record(value):
        with open(ledger + ".new", "w") as f:
            json.dump(value, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(ledger + ".new", ledger)

    print("ready", flush=True)
    while True:
        try:
            state = json.loads(Path(ledger).read_text())
        except FileNotFoundError:
            state = {"at": "empty"}
        if state["at"] in ("done", "unknown"):
            return
        fields = {}
        if state["at"] == "intent" and strategy == "record_unknown":
            record({"at": "unknown"})
            continue
        if strategy in ("lookup", "expiring", "versioned") and (
            state["at"] == "intent" or strategy == "versioned"
        ):
            seen = call("/read")
            if strategy == "expiring" and seen["clock"] <= state["deadline"]:
                time.sleep(0.01)
                continue
            if seen["effects"]:
                record({"at": "done"})
                continue
            fields["version"] = seen["version"]
        if strategy == "expiring":
            fields["deadline"] = call("/read")["clock"] + 0.1
        if strategy != "replay":
            record({"at": "intent"} | fields)
        try:
            if call("/apply", **fields)["applied"]:
                record({"at": "done"})
        except (OSError, http.client.HTTPException):
            pass  # doubt: back to the ledger


# --- destination: one transaction per request, on a real PostgreSQL ----------------------------------------------
SCHEMA = """
create table target(trial text primary key, version int not null default 0);
create table effect(trial text, at timestamptz default clock_timestamp(), version int);
create table seen_key(trial text primary key, at timestamptz default clock_timestamp());
create table history(trial text, at timestamptz default clock_timestamp(), version int, effects int);
"""


class Pool:
    def __init__(self, connect, url, size):
        self.free = queue.Queue()
        for _ in range(size):
            self.free.put(connect(url))

    @contextmanager
    def connection(self):
        c = self.free.get()
        try:
            with c.transaction():
                yield c
        finally:
            self.free.put(c)

    def close(self):
        while not self.free.empty():
            self.free.get().close()


def apply(pool, trial, strategy, body):
    with pool.connection() as c:  # the row lock orders every request and read of one resource
        version = c.execute(
            "select version from target where trial=%s for update", [trial]
        ).fetchone()[0]
        clock = c.execute("select extract(epoch from clock_timestamp())::float8").fetchone()[0]
        if strategy in ("key", "key_forever"):
            if strategy == "key":
                c.execute(
                    "delete from seen_key where trial=%s and at < clock_timestamp() - interval '60 ms'",
                    [trial],
                )
            if not c.execute(
                "insert into seen_key values(%s) on conflict do nothing returning 1", [trial]
            ).fetchone():
                return True  # known key: the first answer is given again
        if strategy == "expiring" and clock > body["deadline"]:
            return False
        if strategy == "versioned":
            if version != body["version"]:
                return False
            version += 1
            c.execute("update target set version=%s where trial=%s", [version, trial])
        c.execute("insert into effect(trial, version) values(%s,%s)", [trial, version])
        snapshot(c, trial)
        return True


def snapshot(c, trial):
    c.execute(
        "insert into history(trial, version, effects) select trial, version,"
        " (select count(*) from effect e where e.trial=t.trial) from target t where trial=%s",
        [trial],
    )


def read(pool, trial, stale):
    with pool.connection() as c:
        c.execute("select 1 from target where trial=%s for update", [trial])
        row = c.execute(
            "select version, effects from history where trial=%s and at <= clock_timestamp() - %s * interval '1 ms'"
            " order by at desc limit 1",
            [trial, 120 if stale else 0],
        ).fetchone() or (0, 0)
        clock = c.execute("select extract(epoch from clock_timestamp())::float8").fetchone()[0]
        return {"version": row[0], "effects": row[1], "clock": clock}


def serve(pool, rng, busy):
    class Relay(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/read":
                return self.answer(read(pool, body["trial"], body["stale"]))
            lost, delay, mute = rng.random() < 0.1, rng.random() * 0.08, rng.random() < 0.25
            busy[body["trial"]] += 1
            try:
                if lost:
                    return None
                time.sleep(delay)
                applied = apply(pool, body["trial"], body["strategy"], body)
            finally:
                busy[body["trial"]] -= 1
            return None if mute else self.answer({"applied": applied})

        def answer(self, value):
            data = json.dumps(value).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                pass  # the worker is dead

    class Server(ThreadingHTTPServer):
        request_queue_size = 256
        daemon_threads = True

        def handle_error(self, *_):
            if not isinstance(sys.exception(), OSError):
                super().handle_error(*_)

    server = Server(("127.0.0.1", 0), Relay)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def one(pool, port, folder, busy, seed, trial, strategy, stale):
    rng = random.Random(seed)
    with pool.connection() as c:
        c.execute("insert into target values(%s)", [trial])
        snapshot(c, trial)
    if strategy == "versioned":

        def other():
            with pool.connection() as c:
                c.execute("update target set version=version+1 where trial=%s", [trial])
                snapshot(c, trial)

        threading.Timer(rng.random() * 0.5, other).start()
    command = [
        sys.executable,
        "-I",
        __file__,
        "worker",
        str(port),
        trial,
        strategy,
        str(int(stale)),
    ]
    command.append(str(folder / trial))
    kills = 0
    for attempt in range(40):
        process = subprocess.Popen(command, stdout=subprocess.PIPE)
        process.stdout.readline()
        if attempt < 2:
            time.sleep(rng.random() * 0.16)
            kills += process.poll() is None
            process.kill()
            process.wait()
        elif process.wait() == 0:
            break
    while busy[trial]:
        time.sleep(0.01)
    with pool.connection() as c:
        effects = c.execute("select count(*) from effect where trial=%s", [trial]).fetchone()[0]
    end = json.loads((folder / trial).read_text())["at"]
    return effects, end, kills


def main():
    import psycopg
    from common import save

    tools = Path(os.environ["AIS_PG_BIN"])
    folder = Path(tempfile.mkdtemp(prefix="ais-crash-"))
    password = secrets.token_hex(16)
    (folder / "pw").write_text(password)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    def tool(name, *args):
        subprocess.run(
            [tools / name, *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

    tool(
        "initdb",
        "-D",
        folder / "db",
        "-U",
        "lab",
        "--auth=scram-sha-256",
        f"--pwfile={folder / 'pw'}",
        "-E",
        "UTF8",
    )
    tool(
        "pg_ctl",
        "-D",
        folder / "db",
        "-l",
        folder / "log",
        "-o",
        f"-h 127.0.0.1 -p {port}",
        "-w",
        "start",
    )
    try:
        url = f"postgresql://lab:{password}@127.0.0.1:{port}/postgres"
        with psycopg.connect(url) as c:
            c.execute(SCHEMA)
            engine = c.execute("show server_version").fetchone()[0]
        out, busy = {}, Counter()
        with ThreadPoolExecutor(PARALLEL) as threads:
            pool = Pool(psycopg.connect, url, 32)
            server = serve(pool, random.Random(20261223), busy)
            for strategy, stale in CONDITIONS:
                name = strategy + ("_stale_reads" if stale else "")
                jobs = [
                    threads.submit(
                        one,
                        pool,
                        server.server_port,
                        folder,
                        busy,
                        f"{name}{i}",
                        f"{name}-{i}",
                        strategy,
                        stale,
                    )
                    for i in range(EFFECTS)
                ]
                rows = [j.result() for j in jobs]
                out[name] = {
                    "effects_wanted": len(rows),
                    "duplicated": sum(e > 1 for e, _, _ in rows),
                    "declared_done_but_absent": sum(end == "done" and not e for e, end, _ in rows),
                    "ended_unknown": sum(end == "unknown" for _, end, _ in rows),
                    "unknown_and_absent": sum(end == "unknown" and not e for e, end, _ in rows),
                    "worker_kills": sum(k for _, _, k in rows),
                }
                print(name, out[name], flush=True)
            server.shutdown()
            pool.close()
    finally:
        tool("pg_ctl", "-D", folder / "db", "-m", "fast", "-w", "stop")
        shutil.rmtree(folder)
    save(
        "effects_crash",
        {"data": "real processes, real PostgreSQL, injected faults", "server": engine, "runs": out},
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["worker"]:
        worker(int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5] == "1", sys.argv[6])
    else:
        main()
