"""Run every test file, split over several databases at the same time. Exit code 0 only if all pass.

AIS_TEST_SERVER is the administrator URL of a disposable PostgreSQL server, without a database name. It
must be on 127.0.0.1, several tests refuse any other host: share the network of its container.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

SHARDS = int(os.getenv("AIS_TEST_SHARDS", "4"))
PLACES = ("tests", "tests/api", "tests/independent", "sdk/python/tests")


def main():
    server = make_url(os.environ["AIS_TEST_SERVER"]).set(drivername="postgresql+psycopg")
    files = [p for place in PLACES for p in Path(place).glob("test_*.py")]
    if os.getenv("AIS_TEST_ONLY"):  # A few files while iterating; the full suite stays the default.
        files = [Path(p) for p in os.environ["AIS_TEST_ONLY"].split()]
    files.sort(key=lambda p: -p.stat().st_size)
    plain = server.set(drivername="postgresql", database="postgres")
    runs = []
    with psycopg.connect(plain.render_as_string(False), autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname='suite'").fetchone():
            conn.execute("CREATE ROLE suite LOGIN PASSWORD 'suite'")
        for i in range(SHARDS):
            name = f"qualif{sys.version_info.minor}_{i}_test"
            conn.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
            conn.execute(f"CREATE DATABASE {name} OWNER suite")
            admin = server.set(database=name)
            env = os.environ | {
                "TEST_ADMIN_DATABASE_URL": admin.render_as_string(False),
                "TEST_DATABASE_URL": admin.set(username="suite", password="suite").render_as_string(
                    False
                ),
            }
            log = Path(f"/tmp/shard{i}.log").open("w+")  # noqa: SIM115 - read after the run
            command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-rfEs"]
            command += ["-o", "addopts=", f"--basetemp=/tmp/pytest{i}", *map(str, files[i::SHARDS])]
            runs.append(
                (subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT), log)
            )
    failed = 0
    for i, (process, log) in enumerate(runs):
        failed |= process.wait()
        log.seek(0)
        lines = log.read().splitlines()
        print(f"shard {i}: exit {process.returncode}, {lines[-1].strip('= ')}", flush=True)
        for line in lines:
            if re.match(r"FAILED|ERROR|SKIPPED|E   \S", line):
                print("  " + line[:300])
        if process.returncode and os.getenv("AIS_TEST_ONLY"):  # A few files: show the whole report.
            print("\n".join(lines[-400:]))
    print("python", sys.version.split()[0], sys.platform, os.uname().machine)
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main())
