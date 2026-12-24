"""Whole test suite against a disposable PostgreSQL, in one command. Needs Docker, nothing else.

    python scripts/test_postgres.py            # build both images, run the suite, remove the containers
    python scripts/test_postgres.py --python 3.12 --keep-images
    python scripts/test_postgres.py --only tests/api/test_executor.py   # a few files while iterating

The suite runs on Linux inside the image of tests/qualification/Dockerfile (every extra installed, alembic
included), against a PostgreSQL container started for this run with a random password that is never printed.
Both containers are removed at the end, pass or fail. Exit code 0 only if every shard passes.
"""

import argparse
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = secrets.token_hex(4)
DB, TESTS = f"ais-test-db-{RUN}", f"ais-tests-{RUN}"


def docker(*args, check=True, **kw):
    return subprocess.run(["docker", *args], check=check, **kw)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--python", default="3.13", choices=("3.12", "3.13", "3.14"))
    parser.add_argument("--shards", default="4")
    parser.add_argument(
        "--keep-images", action="store_true", help="accepted for clarity: images are always kept"
    )
    parser.add_argument("--only", nargs="+", metavar="FILE", help="run these test files only")
    options = parser.parse_args()
    db_image, test_image = "ais-db:test", f"ais-tests:{options.python}"
    docker(
        "build",
        "-q",
        "-f",
        "Dockerfile.pilot-db",
        "-t",
        db_image,
        ".",
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
    )
    docker(
        "build",
        "-q",
        "-f",
        "tests/qualification/Dockerfile",
        "--build-arg",
        f"PYTHON={options.python}",
        "-t",
        test_image,
        ".",
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
    )
    password = secrets.token_urlsafe(24)
    env = os.environ | {"POSTGRES_PASSWORD": password}
    try:
        docker(
            "run",
            "-d",
            "--name",
            DB,
            "-e",
            "POSTGRES_USER=suite_admin",
            "-e",
            "POSTGRES_PASSWORD",
            db_image,
            "-c",
            "max_connections=400",
            env=env,
            stdout=subprocess.DEVNULL,
        )
        for _ in range(60):
            ready = docker(
                "exec",
                DB,
                "pg_isready",
                "-h",
                "127.0.0.1",
                "-U",
                "suite_admin",
                check=False,
                capture_output=True,
            )
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            sys.exit("PostgreSQL did not become ready in 60 s")
        env["AIS_TEST_SERVER"] = f"postgresql://suite_admin:{password}@127.0.0.1:5432"
        env["AIS_TEST_SHARDS"] = options.shards
        env["AIS_TEST_ONLY"] = " ".join(options.only or [])
        result = docker(
            "run",
            "--rm",
            "--init",
            "--name",
            TESTS,
            "--network",
            f"container:{DB}",
            "-e",
            "AIS_TEST_SERVER",
            "-e",
            "AIS_TEST_SHARDS",
            "-e",
            "AIS_TEST_ONLY",
            test_image,
            check=False,
            env=env,
        )
        return result.returncode
    finally:
        docker("rm", "-f", TESTS, DB, check=False, capture_output=True)


if __name__ == "__main__":
    sys.exit(main())
