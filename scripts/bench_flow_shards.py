"""Level-2 Flow routing experiment: two local PostgreSQL clusters and real HTTP APIs.

The gateway keeps a central credential row locked until the shard response.
Each shard has a fixed half-quota. The sum is safe, but unavailable capacity
cannot be borrowed and this is not a production routing or account service.
Only synthetic tenants and a new disposable PostgreSQL cluster are used.
"""

import argparse
import ctypes
import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from backend.billing import DEFAULT_PLANS
from demos.loopback import test_database
from scripts.bench_flow_v2 import quantiles
from scripts.bench_t78 import rss


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class ShardCluster:
    def __init__(self, binary, root):
        self.binary, self.root = binary, root
        self.address = port()
        self.data = root / "pgdata"
        self.admin_password = secrets.token_hex(32)
        self.app_password = secrets.token_hex(32)
        self.running = False

    def command(self, name, *args):
        subprocess.run(
            [str(self.binary / (name + ".exe")), *map(str, args)],
            check=True,
            stdout=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def start(self):
        self.command(
            "pg_ctl",
            "-D",
            self.data,
            "-l",
            self.root / "postgres.log",
            "-o",
            f"-h 127.0.0.1 -p {self.address}",
            "-w",
            "start",
        )
        self.running = True

    def stop(self, mode="fast"):
        if self.running:
            self.command("pg_ctl", "-D", self.data, "-m", mode, "-w", "stop")
            self.running = False

    def provision(self):
        self.root.mkdir()
        pwfile = self.root / "init-password"
        pwfile.write_text(self.admin_password, encoding="utf-8")
        self.command(
            "initdb",
            "-D",
            self.data,
            "-U",
            "c3_shard_admin",
            "--encoding=UTF8",
            "--locale=C",
            "--auth=scram-sha-256",
            "--pwfile=" + str(pwfile),
        )
        self.start()
        admin = URL.create(
            "postgresql",
            username="c3_shard_admin",
            password=self.admin_password,
            host="127.0.0.1",
            port=self.address,
            database="postgres",
        )
        with psycopg.connect(admin.render_as_string(hide_password=False), autocommit=True) as conn:
            conn.execute(
                sql.SQL("CREATE ROLE c3_flow LOGIN PASSWORD {}").format(
                    sql.Literal(self.app_password)
                )
            )
            conn.execute("CREATE DATABASE c3_flow_shard_test OWNER c3_flow")
        return admin.set(
            drivername="postgresql+psycopg",
            username="c3_flow",
            password=self.app_password,
            database="c3_flow_shard_test",
        )


def migrate(url):
    env = os.environ | {"DATABASE_URL": url.render_as_string(hide_password=False)}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env=env,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


class Api:
    def __init__(self, url, plans):
        self.env = os.environ | {
            "DATABASE_URL": url.render_as_string(hide_password=False),
            "AIS_PLANS_FILE": str(plans),
        }
        self.address = port()
        self.base = f"http://127.0.0.1:{self.address}/v1/"
        self.process = None

    def start(self):
        self.process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.address),
                "--no-access-log",
                "--log-level",
                "critical",
            ],
            env=self.env,
            stdout=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        with httpx.Client(timeout=1, trust_env=False) as client:
            for _ in range(300):
                if self.process.poll() is not None:
                    raise RuntimeError("API exited during startup")
                try:
                    if client.get(self.base + "health").status_code == 200:
                        return
                except httpx.TransportError:
                    pass
                time.sleep(0.05)
        raise RuntimeError("API startup timed out")

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=15)


def process_cpu(pid):
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.c_void_p] * 4
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise ctypes.WinError()
    try:
        created, exited, kernel_cpu, user_cpu = (ctypes.c_uint64() for _ in range(4))
        if not kernel.GetProcessTimes(
            handle,
            ctypes.byref(created),
            ctypes.byref(exited),
            ctypes.byref(kernel_cpu),
            ctypes.byref(user_cpu),
        ):
            raise ctypes.WinError()
        return (kernel_cpu.value + user_cpu.value) / 10**7
    finally:
        kernel.CloseHandle(handle)


def process_rss(pid):
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x410, False, pid)  # query information + VM read
    if not handle:
        raise ctypes.WinError()
    try:
        data = (ctypes.c_uint64 * 10)()
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.c_void_p(handle), ctypes.byref(data), ctypes.sizeof(data)
        ):
            raise ctypes.WinError()
        return data[2]
    finally:
        kernel.CloseHandle(handle)


class GatewayError(Exception):
    def __init__(self, status):
        self.status = status


class Gateway:
    def __init__(self, registry, apis):
        self.registry, self.apis = registry, apis
        self.client = httpx.Client(
            timeout=30, trust_env=False, limits=httpx.Limits(max_connections=40)
        )

    def shard(self, tree):
        if not re.fullmatch("[a-f0-9]{64}", tree):
            raise GatewayError(422)
        return int(tree, 16) % len(self.apis)

    def call(self, secret, *, tree=None, operation=None, creation=None):
        with self.registry.begin() as conn:
            key = conn.execute(
                text("""SELECT org,id,role,modules FROM api_keys
              WHERE digest=:digest AND NOT revoked FOR SHARE"""),
                {"digest": hashlib.sha256(secret.encode()).hexdigest()},
            ).one_or_none()
            if key is None:
                raise GatewayError(401)
            if "sync" not in key.modules or key.role not in ("manager", "agent", "reader"):
                raise GatewayError(403)
            if key.role == "reader" and (creation is not None or operation is not None):
                raise GatewayError(403)
            if creation is not None:
                tree = digest(["flow_tree_v1", key.org, key.id, creation["request_id"]])
                method, endpoint, body = "POST", "sync/flows", creation
            elif operation is not None:
                method, endpoint, body = "POST", f"sync/flows/{tree}/ops", operation
            else:
                method, endpoint, body = "GET", f"sync/flows/{tree}", None
            api = self.apis[self.shard(tree)]
            response = self.client.request(
                method, api.base + endpoint, json=body, headers={"X-API-Key": secret}
            )
            if creation is not None and response.is_success:
                assert response.json()["tree"] == tree
            return response


def identity(engines, org, role):
    secret, kid = "ais_" + secrets.token_urlsafe(32), uuid4().hex
    for engine in engines:
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO organizations(id) VALUES (:org) ON CONFLICT DO NOTHING"),
                {"org": org},
            )
            conn.execute(
                text("""INSERT INTO api_keys(digest,id,org,role,modules)
                         VALUES(:digest,:kid,:org,:role,ARRAY['sync'])"""),
                {
                    "digest": hashlib.sha256(secret.encode()).hexdigest(),
                    "kid": kid,
                    "org": org,
                    "role": role,
                },
            )
    return kid, secret


def effect(flow, index):
    return {
        "op": "effect",
        "flow": flow,
        "epoch": 1,
        "key": f"effect-{index}",
        "right": "compute",
        "cost": 1,
        "payload_sha256": "a" * 64,
    }


def usage(engine, org):
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        return conn.execute(
            text("""SELECT coalesce(sum(count),0)::bigint
          FROM usage_counters WHERE org=:org AND module='*'"""),
            {"org": org},
        ).scalar_one()


def run_case(engines, apis, workers, operations, *, recovery_cluster=None):
    org = uuid4().hex
    owner_id, owner = identity(engines, org, "manager")
    agents = [identity(engines, org, "agent") for _ in range(7)]
    gateway = Gateway(engines[0], apis)
    trees, targets = [], []
    expected = Counter()
    try:
        for i in range(8):
            request_id = next(
                f"tree-{i}-{n}"
                for n in range(1000)
                if gateway.shard(digest(["flow_tree_v1", org, owner_id, f"tree-{i}-{n}"]))
                == i % len(apis)
            )
            root = gateway.call(
                owner,
                creation={
                    "request_id": request_id,
                    "flow": "root",
                    "rights": ["compute"],
                    "budget": 10000,
                    "deadline": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                },
            )
            root.raise_for_status()
            tree = root.json()["tree"]
            trees.append(tree)
            for j, (kid, secret) in enumerate(agents):
                flow = f"child-{j}"
                spawned = gateway.call(
                    owner,
                    tree=tree,
                    operation={
                        "op": "spawn",
                        "parent": "root",
                        "child": flow,
                        "epoch": 1,
                        "rights": ["compute"],
                        "budget": 1000,
                        "holder": kid,
                    },
                )
                spawned.raise_for_status()
                targets.append((tree, flow, secret))
        for i in range(operations):
            tree, flow, _ = targets[i % len(targets)]
            expected[tree, flow] += 1

        def act(i):
            tree, flow, secret = targets[i % len(targets)]
            start = time.perf_counter()
            response = gateway.call(secret, tree=tree, operation=effect(flow, i))
            response.raise_for_status()
            return (
                (time.perf_counter() - start) * 1000,
                len(response.request.content),
                len(response.content),
            )

        cpu_before = [process_cpu(api.process.pid) for api in apis]
        cpu = time.process_time()
        start = time.perf_counter()
        with ThreadPoolExecutor(workers) as pool:
            samples = list(pool.map(act, range(operations)))
        elapsed = time.perf_counter() - start
        gateway_cpu = time.process_time() - cpu
        api_cpu = sum(
            process_cpu(api.process.pid) - before
            for api, before in zip(apis, cpu_before, strict=True)
        )
        for tree in trees:
            response = gateway.call(owner, tree=tree)
            response.raise_for_status()
            view = response.json()
            assert view["effects"] == sum(n for (t, _), n in expected.items() if t == tree)
            for fid, flow in view["flows"].items():
                assert flow["spent"] == expected[tree, fid] and flow["available"] >= 0
        counts = [usage(engine, org) for engine in engines]
        assert sum(counts) == 64 + operations + 8
        assert all(n <= 5000 for n in counts)
        result = {
            "partitions": len(apis),
            "workers": workers,
            "trees_per_partition": dict(Counter(gateway.shard(t) for t in trees)),
            "operations": operations,
            "throughput_ops_s": operations / elapsed,
            "latency_ms": quantiles([r[0] for r in samples]),
            "gateway_cpu_s": gateway_cpu,
            "api_cpu_s": api_cpu,
            "gateway_rss_bytes": rss(),
            "api_rss_bytes_sampled_sum": sum(process_rss(api.process.pid) for api in apis),
            "request_body_bytes": sum(r[1] for r in samples),
            "response_body_bytes": sum(r[2] for r in samples),
            "usage_per_partition": counts,
            "invariants_verified": True,
            "external_spend": 0,
            "llm_tokens_consumed": 0,
        }
        if recovery_cluster is not None:
            remote = next(t for t in trees if gateway.shard(t) == 1)
            local = next(t for t in trees if gateway.shard(t) == 0)
            lost = effect("root", "lost-response")
            committed = gateway.call(owner, tree=remote, operation=lost)
            committed.raise_for_status()
            recovery_cluster.stop("immediate")
            try:
                # The committed response was lost to the caller. No fallback to a different
                # shard is safe. The other partition must still serve its own tree.
                unavailable = gateway.call(owner, tree=remote, operation=lost)
                assert unavailable.status_code >= 500
                gateway.call(
                    owner, tree=local, operation=effect("root", "during-outage")
                ).raise_for_status()
            finally:
                recovery_cluster.start()
            replay = gateway.call(owner, tree=remote, operation=lost)
            replay.raise_for_status()
            assert replay.json()["seq"] == committed.json()["seq"]
            final = gateway.call(owner, tree=remote).json()
            assert final["flows"]["root"]["spent"] == 1
            foreign_id, foreign = identity(engines, uuid4().hex, "manager")
            try:
                assert gateway.call(foreign, tree=remote).status_code == 404
            finally:
                for engine in engines:
                    with engine.begin() as conn:
                        conn.execute(
                            text("UPDATE api_keys SET revoked=true WHERE id=:kid"),
                            {"kid": foreign_id},
                        )
            with engines[0].begin() as conn:
                conn.execute(
                    text("UPDATE api_keys SET revoked=true WHERE id=:kid"), {"kid": owner_id}
                )
            try:
                gateway.call(owner, tree=remote, operation=effect("root", "revoked"))
            except GatewayError as error:
                assert error.status == 401
            else:
                raise AssertionError("Centrally revoked credential could still act")
            result["recovery"] = {
                "unavailable_status": unavailable.status_code,
                "other_partition_available": True,
                "replay_once": True,
                "tenant_isolation": True,
                "central_revocation": True,
            }
        return result
    finally:
        gateway.client.close()
        for engine in engines:
            with engine.begin() as conn:
                conn.execute(text("UPDATE api_keys SET revoked=true WHERE org=:org"), {"org": org})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument("--operations", type=int, default=400)
    parser.add_argument("--workers", type=int, nargs="+", default=[8, 16, 32])
    parser.add_argument("--smoke", action="store_true", help="one run per partition count")
    args = parser.parse_args()
    if not 32 <= args.operations <= 2000:
        parser.error("operations 32..2000")
    if any(not 1 <= c <= 32 for c in args.workers):
        parser.error("workers 1..32")
    primary = test_database()
    root = Path(".local").resolve() / ("c3-flow-shards-" + uuid4().hex[:8])
    cluster = ShardCluster(args.pg_bin.resolve(), root)
    apis = []
    engines = []
    try:
        secondary = cluster.provision()
        plans = root / "plans.json"
        catalog = json.loads(json.dumps(DEFAULT_PLANS))
        catalog["free"]["requests_per_month"] = 5000
        plans.write_text(json.dumps(catalog), encoding="utf-8")
        for url in (primary, secondary):
            migrate(url)
            engines.append(
                create_engine(
                    url, hide_parameters=True, pool_pre_ping=True, pool_size=16, max_overflow=24
                )
            )
            api = Api(url, plans)
            apis.append(api)
            api.start()
        results = []
        for partitions in (1, 2) if args.smoke else (1, 2, 2, 1):
            for workers in args.workers:
                result = run_case(engines[:partitions], apis[:partitions], workers, args.operations)
                results.append(result)
                print(
                    partitions,
                    workers,
                    result["throughput_ops_s"],
                    result["latency_ms"],
                    flush=True,
                )
        recovery = run_case(engines, apis, 8, 32, recovery_cluster=cluster)
        report = {
            "scope": "two local clusters, fixed 5000 quota each, central credential lock, "
            "same tree always on one shard; ABBA; no cross-shard quota borrowing",
            "cases": results,
            "recovery": recovery,
        }
        with args.output.open("x", encoding="utf-8") as file:
            json.dump(report, file, indent=2)
    finally:
        for api in apis:
            api.stop()
        for engine in engines:
            engine.dispose()
        cluster.stop()


if __name__ == "__main__":
    main()
