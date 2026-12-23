import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from ais_client import APIError, Client

from demos.loopback import local_server
from scripts.t75_pilot import MCP_CLIENT


def test_independent_reading_via_mcp_and_api(db):
    from backend.core import issue, revoke

    org = uuid4().hex
    keys = [issue(org, role, ["sync"]) for role in ("manager", "agent", "reviewer")]
    try:
        with (
            local_server() as base,
            Client(base, keys[0][1]) as manager,
            Client(base, keys[1][1]) as agent,
            Client(base, keys[2][1]) as reviewer,
        ):
            ws = manager.sync(
                "create_workspace", request_id="ws", members=[k[0] for k in keys[1:]]
            )["workspace"]
            contract = manager.request_observation(
                {
                    "request_id": "room",
                    "workspace": ws,
                    "measurement": "temperature",
                    "unit": "celsius",
                    "max_age_seconds": 60,
                    "deadline": (datetime.now(UTC) + timedelta(minutes=3)).isoformat(),
                }
            )
            obs = contract["id"]
            lease = agent.sync("claim_task", request_id="claim", workspace=ws, task=obs, revision=1)
            reading = {
                "revision": 1,
                "epoch": lease["epoch"],
                "value": "21.5",
                "observed_at": datetime.now(UTC).isoformat(),
                "evidence_sha256": "a" * 64,
            }
            with pytest.raises(APIError) as err:
                agent.collect_observation(
                    obs,
                    reading
                    | {"observed_at": (datetime.now(UTC) - timedelta(minutes=5)).isoformat()},
                )
            assert err.value.code == "reading_outside_window"
            assert agent.collect_observation(obs, reading) == agent.collect_observation(
                obs, reading
            )
            assert not manager.observation_status(obs)["observation_verified"]
            with pytest.raises(APIError) as err:
                agent.validate_observation(obs, reading)
            assert err.value.status == 403
            with pytest.raises(APIError) as err:
                reviewer.validate_observation(obs, reading | {"value": "22"})
            assert err.value.code == "measurement_mismatch"
            program = (
                MCP_CLIENT
                + """
m=MCP(c["key"])
try:
    result=m.tool("ais_sync_validate_observation", c["args"])
    assert result==m.tool("ais_sync_validate_observation", c["args"])
finally:
    m.close()
"""
            )
            args = {"observation_id": obs, "reading": reading | {"evidence_sha256": "b" * 64}}
            run = subprocess.run(
                [sys.executable, "-c", program],
                input=json.dumps({"key": keys[2][1], "args": args, "base": base}),
                text=True,
                capture_output=True,
                check=False,
                timeout=60,
                env={
                    **os.environ,
                    "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "sdk" / "python"),
                },
            )
            assert run.returncode == 0, run.stderr
            status = manager.observation_status(obs)
            assert status["observation_verified"] and status["task_state"] == "reviewed"
            assert status["collection"]["actor"] == keys[1][0]
            assert status["validation"]["actor"] == keys[2][0]
    finally:
        for key_id, _ in keys:
            revoke(key_id)
