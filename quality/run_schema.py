"""Run Schemathesis against the real API on a dedicated local test database."""

import os
import subprocess
from pathlib import Path
from uuid import uuid4

from demos.loopback import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    # This subprocess must never reuse an operator signing key or a private plan catalogue.
    for name in (
        "AIS_SIGNING_KEY_DIR",
        "AIS_SIGNING_KEY_FILE",
        "AIS_CERTIFICATE_TRUST_FILE",
        "AIS_PLANS_FILE",
    ):
        os.environ.pop(name, None)
    artifacts = ROOT / ".local/quality"
    artifacts.mkdir(parents=True, exist_ok=True)
    with local_server() as base:
        from backend.billing import CAPABILITIES
        from backend.core import issue, revoke

        key_id, key = issue(uuid4().hex, "manager", CAPABILITIES)
        try:
            env = {
                name: value
                for name, value in os.environ.items()
                if name.upper()
                in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LD_LIBRARY_PATH"}
            }
            env.update(AIS_QUALITY_API_URL=base, AIS_QUALITY_API_KEY=key, PYTHONUTF8="1")
            interpreter = ROOT / (
                "quality/.venv/Scripts/python.exe"
                if os.name == "nt"
                else "quality/.venv/bin/python"
            )
            with (artifacts / "schemathesis.log").open("w", encoding="utf-8") as log:
                result = subprocess.run(
                    [
                        str(interpreter),
                        "-m",
                        "pytest",
                        "-q",
                        "-o",
                        "addopts=",
                        "-p",
                        "no:cacheprovider",
                        "--junitxml",
                        str(artifacts / "schemathesis.xml"),
                        str(ROOT / "quality/test_api_schema.py"),
                    ],
                    cwd=ROOT,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=300,
                    check=False,
                )
            return result.returncode
        finally:
            revoke(key_id)


if __name__ == "__main__":
    raise SystemExit(main())
