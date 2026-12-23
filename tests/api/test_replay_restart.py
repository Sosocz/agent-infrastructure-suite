"""Replay a sealed mission in a fresh API process after the source output changes."""

import json
import subprocess
import sys
from hashlib import sha256

from tests.api.test_replay import new_job


def test_closed_mission_replays_original_observation_after_restart(api, tmp_path):
    from backend.core import issue

    artifact = tmp_path / "provider-output"
    artifact.write_bytes(b"first reply")
    job, event = new_job(api)
    original = sha256(artifact.read_bytes()).hexdigest()
    event["data"]["items"][0]["sha256"] = original
    api("POST", "events", event, role="observer")
    api("POST", f"jobs/{job}/close")
    sealed = api("GET", f"jobs/{job}/replay")
    artifact.write_bytes(b"changed provider reply")
    late = event | {
        "event_id": "changed",
        "data": {
            "items": [
                {**event["data"]["items"][0], "sha256": sha256(artifact.read_bytes()).hexdigest()}
            ]
        },
    }
    api("POST", "events", late, role="observer", code=409)

    # Import the app and open a fresh connection pool in a new interpreter.
    worker = """
import json, sys
from fastapi.testclient import TestClient
from backend.main import app
job, key = json.load(sys.stdin)
with TestClient(app) as client:
    response = client.get(f"/v1/jobs/{job}/replay", headers={"X-API-Key": key})
    response.raise_for_status()
    print(json.dumps(response.json()))
"""
    manager = issue(api.org, "manager")[1]
    child = subprocess.run(
        [sys.executable, "-c", worker],
        input=json.dumps([job, manager]),
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    assert sealed["matches"] and sealed["event_count"] == 1
    assert json.loads(child.stdout) == sealed
