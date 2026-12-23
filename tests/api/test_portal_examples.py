"""The four programs shown on the site run as printed against the real API."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "apps/dashboard/lib/verify-examples.ts"
SDK = ROOT / "sdk/typescript/dist/index.js"


@pytest.mark.skipif(
    not (shutil.which("node") and SOURCE.is_file() and SDK.is_file()), reason="requires built SDK"
)
def test_site_examples_run_as_printed(db, monkeypatch, tmp_path):
    from backend.admin import run
    from backend.core import issue
    from demos.loopback import local_server

    tmp_path.chmod(0o700)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(tmp_path))
    monkeypatch.setenv("AIS_SIGNING_RING", uuid4().hex)
    run(["signing-key", "init"])
    script = f"import({json.dumps(SOURCE.as_uri())}).then(m=>console.log(JSON.stringify(m.VERIFY_EXAMPLES)))"
    printed = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    examples = json.loads(printed.stdout)
    assert [e["label"] for e in examples] == ["REST", "Python", "TypeScript", "MCP"]
    org = uuid4().hex
    manager = issue(org, "manager", ("verify",))[1]
    observer_id, observer = issue(org, "observer", ("verify",))
    with local_server() as url:
        for example in examples:
            file = tmp_path / example["title"]
            code = example["code"].replace('"@ais/sdk"', json.dumps(SDK.as_uri()))
            file.write_text(code, encoding="utf-8")
            env = os.environ | {
                "AIS_API_URL": url,
                "AIS_MANAGER_KEY": manager,
                "AIS_OBSERVER_KEY": observer,
                "AIS_OBSERVER_ID": observer_id,
                "AIS_REQUEST_ID": uuid4().hex,
                "PYTHONPATH": str(ROOT / "sdk/python"),
            }
            command = ["node"] if file.suffix == ".mts" else [sys.executable]
            done = subprocess.run(  # noqa: PLW1510
                [*command, str(file)], env=env, capture_output=True, text=True, timeout=60
            )
            assert done.returncode == 0, (example["label"], done.stderr[-2000:])
            assert done.stdout.split()[-2:] == ["accept", "current"], (
                example["label"],
                done.stdout,
            )
