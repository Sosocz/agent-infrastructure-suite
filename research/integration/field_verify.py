"""Run a real CLI observer against a loopback test API and verify the resulting receipts."""

import argparse
import json
import os
import subprocess
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

from ais_client import Client
from ais_client.verify import verify_certificate_offline

from demos.loopback import local_server


def exercise(client_root):
    root = Path(".local").resolve() / ("criteria-field-" + uuid4().hex)
    root.mkdir(mode=0o700)
    python = client_root / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    if not python.is_file():
        raise ValueError("install the client group in the extracted client first")
    keys = root / "signer"
    keys.mkdir(mode=0o700)
    os.environ["AIS_SIGNING_KEY_DIR"] = str(keys)
    os.environ["AIS_SIGNING_RING"] = uuid4().hex
    plan = {
        "items": ["north", "south"],
        "critical": ["north"],
        "revision": "batch-1",
        "schema": {
            "type": "object",
            "required": ["total", "comment"],
            "properties": {
                "comment": {"type": "string", "minLength": 1},
                "total": {"type": "integer", "const": 47},
            },
        },
    }
    planfile = root / "plan.json"
    planfile.write_text(json.dumps(plan), encoding="utf-8")
    safe = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "LANG"}
    }

    def invoke(*args, credentials=None):
        env = safe | {"PYTHONPATH": str(client_root / "sdk/python"), "PYTHONUTF8": "1"}
        env.update(credentials or {})
        proc = subprocess.run(
            [python, "-m", "integrations.verify.criteria", planfile, *args],
            cwd=client_root,
            env=env,
            timeout=30,
            capture_output=True,
            check=True,
        )
        return json.loads(proc.stdout)

    precommit = invoke()
    results = []
    with local_server() as base, ExitStack() as stack:
        from backend.admin import run
        from backend.core import issue, revoke

        org = uuid4().hex
        run(["signing-key", "init"])
        mid, manager_key = issue(org, "manager", ["verify"])
        stack.callback(revoke, mid)
        oid, observer_key = issue(org, "observer", ["verify"])
        stack.callback(revoke, oid)
        manager = stack.enter_context(Client(base, manager_key)).verify
        for mode in ["valid", "wrong", "missing"]:
            job = manager.prepare(precommit | {"observer": oid, "request_id": mode})
            jobfile = root / (mode + ".json")
            jobfile.write_text(json.dumps(job), encoding="utf-8")
            snapshot = root / mode
            snapshot.mkdir()
            # Fresh text is not part of the precommitted plan.
            for name in plan["items"]:
                if mode == "missing" and name == "north":
                    continue
                total = 46 if mode == "wrong" and name == "south" else 47
                (snapshot / (name + ".json")).write_text(
                    json.dumps({"total": total, "comment": uuid4().hex}), encoding="utf-8"
                )
            args = ["--job", jobfile, "--snapshot", snapshot]
            event = invoke(*args)
            credentials = {"AIS_API_URL": base, "AIS_OBSERVER_KEY": observer_key}
            for repeat in (False, True):
                assert invoke(*args, "--submit", credentials=credentials)["duplicate"] is repeat
            report = manager.finalize(job["id"])
            verified = verify_certificate_offline(
                manager.certificate(job["id"]),
                run(["trust-export", org]),
                organization=org,
                job_id=job["id"],
                scope=job["scope"],
            )
            decision = verified["claims"]["decision"]
            assert report["decision"] == decision and (decision == "accept") == (mode == "valid")
            results.append(
                {
                    "case": mode,
                    "observations": [r["status"] for r in event["data"]["items"]],
                    "signed_decision": decision,
                    "offline_verified": True,
                    "idempotent": True,
                }
            )
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("client_root", type=Path)
    result = exercise(cli.parse_args().client_root.resolve())
    print(result)
    Path("research/validation/verify-field.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
