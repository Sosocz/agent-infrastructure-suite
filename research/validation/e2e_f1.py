"""F1 on the real API: an early 'reject' on an open mission is undone by later evidence.

Starts the FastAPI app on 127.0.0.1:8766 against the local test database, creates an
isolated organization `validation-f1-*`, never prints keys. Run from the repo root:
    .venv/Scripts/python research/validation/e2e_f1.py
"""

import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
url_file = ROOT / ".local" / "url"
os.environ.setdefault("DATABASE_URL", url_file.read_text().strip() if url_file.exists() else "")
if not os.environ["DATABASE_URL"]:
    raise SystemExit("DATABASE_URL absent")
API = "http://127.0.0.1:8766"


def call(method, path, body=None, key=None):
    req = urllib.request.Request(
        API + "/v1/" + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **({"X-API-Key": key} if key else {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def wait():
    for _ in range(80):
        try:
            urllib.request.urlopen(API + "/docs", timeout=2)
            return
        except urllib.error.HTTPError:
            return
        except OSError:
            time.sleep(0.5)
    raise SystemExit("api timeout")


def state(job, manager):
    s, report = call("GET", f"contracts/{job}/report", None, manager)
    s2, cert = call("GET", f"jobs/{job}/certificate", None, manager)
    cov = cert.get("coverage", {}) if isinstance(cert, dict) else {}
    return {
        "report_http": s,
        "decision": report.get("decision") if isinstance(report, dict) else report,
        "threshold_state": report.get("threshold_state") if isinstance(report, dict) else None,
        "violations": report.get("violations") if isinstance(report, dict) else None,
        "certificate_http": s2,
        "certificate_decision": cert.get("decision") if isinstance(cert, dict) else cert,
        "coverage_upper": cov.get("coverage_upper"),
        "impossible_items": cov.get("impossible_items"),
        "conflicts": cov.get("conflicts"),
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    api = subprocess.Popen(
        [
            str(ROOT / ".venv/Scripts/python.exe"),
            "-m",
            "uvicorn",
            "backend.main:app",
            "--port",
            "8766",
            "--host",
            "127.0.0.1",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        wait()
        from backend.core import issue

        org = "validation-f1-" + uuid.uuid4().hex[:8]
        manager = issue(org, "manager")[1]
        observer = issue(org, "observer")[1]
        s, job = call(
            "POST",
            "jobs",
            {"name": "F1 (validation)", "items": {"a": 1, "b": 1}, "critical": ["a"]},
            manager,
        )
        assert s == 200, (s, job)
        job = job["id"]
        s, c = call("POST", "contracts", {"job_id": job, "minimum_coverage": "1"}, manager)
        assert s == 200, (s, c)
        steps = {"0_created": state(job, manager)}
        s, e = call(
            "POST",
            "events",
            {
                "job_id": job,
                "event_id": "imp-a",
                "data": {"items": [{"item": "a", "status": "impossible_for_epoch"}]},
            },
            observer,
        )
        steps["1_impossible_a"] = {"event_http": s, **state(job, manager)}
        s, e = call(
            "POST",
            "events",
            {
                "job_id": job,
                "event_id": "proof-a",
                "data": {
                    "items": [
                        {"item": "a", "status": "success", "format": "json", "sha256": "d" * 64}
                    ]
                },
            },
            observer,
        )
        steps["2_proof_a"] = {
            "event_http": s,
            "event_body": e if s != 200 else None,
            **state(job, manager),
        }
        flipped = (
            steps["1_impossible_a"]["decision"] == "reject"
            and steps["2_proof_a"]["decision"] != "reject"
        )
        out = {"org_prefix": "validation-f1-", "steps": steps, "reject_then_not_reject": flipped}
        print(json.dumps(out, indent=1, ensure_ascii=False))
        (pathlib.Path(__file__).with_name("e2e_f1.json")).write_text(
            json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8"
        )
    finally:
        api.terminate()
        api.wait(timeout=10)


if __name__ == "__main__":
    main()
