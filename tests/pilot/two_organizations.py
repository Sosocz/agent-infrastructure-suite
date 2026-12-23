"""Two organizations on a running pilot, through its public TLS address. Needs the test image.

docker build -f tests/qualification/Dockerfile -t ais-tests .
python tests/pilot/two_organizations.py [report.json]
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infrastructure/pilot"))
import pilot


def answer(letters, name, content):
    draft = letters / (name + ".draft")
    draft.write_text(json.dumps(content))
    draft.replace(letters / name)


def main():
    values = pilot.settings()
    authority = pilot.output(
        "exec", "-T", "proxy", "cat", "/data/caddy/pki/authorities/local/root.crt"
    )
    folder = Path(tempfile.mkdtemp(prefix="ais-letters-"))
    folder.chmod(0o777)
    (folder / "authority.crt").write_text(authority + "\n")
    runs = {}
    for org, partner in (("atlas", "boreal"), ("boreal", "atlas")):
        runs[org] = subprocess.Popen(
            [
                "docker",
                "run",
                "--rm",
                "--init",
                "--network",
                "ais-pilot_edge",
                "--name",
                "ais-" + org,
            ]
            + [
                "-v",
                f"{folder}:/letters",
                "-v",
                f"{ROOT / 'tests/pilot'}:/work/tests/pilot:ro",
                "-e",
                "AIS_CA_FILE=/letters/authority.crt",
            ]
            + ["-e", f"AIS_API_URL=https://{values['AIS_API_HOST']}", "-e", "PYTHONWARNINGS=ignore"]
            + [os.getenv("AIS_TEST_IMAGE", "ais-tests")]
            + ["python", "-m", "tests.pilot.organization", org, partner]
        )
    served = set()
    while any(run.poll() is None for run in runs.values()):
        for org in runs:
            for letter, reply in ((".verify", ".verified"), (".invited", ".code")):
                path = folder / (org + letter)
                if path in served or not path.exists():
                    continue
                served.add(path)
                content = json.loads(path.read_text())
                if letter == ".verify":
                    out = [json.loads(pilot.admin_command("verify-email", e)) for e in content]
                else:
                    out = json.loads(pilot.admin_command("invitation-code", *content))
                answer(folder, org + reply, out)
        if any(run.poll() not in (None, 0) for run in runs.values()):
            time.sleep(2)
            break
        time.sleep(0.3)
    codes = {org: run.poll() for org, run in runs.items()}
    for org, code in codes.items():
        if code is None:
            subprocess.run(
                ["docker", "rm", "-f", "ais-" + org], stdout=subprocess.DEVNULL, check=False
            )
    report = {}
    for org in runs:
        path = folder / (org + ".result")
        report[org] = (
            json.loads(path.read_text()) if path.exists() else {"checks": {"finished": False}}
        )
        for name, good in report[org]["checks"].items():
            print("OK  " if good else "FAIL", org, name)
        print(
            "    ",
            org,
            json.dumps({k: v for k, v in report[org].get("facts", {}).items() if k != "usage"}),
        )
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(report, indent=1) + "\n", newline="\n")
    return any(codes.values()) or not all(all(r["checks"].values()) for r in report.values())


if __name__ == "__main__":
    sys.exit(main())
