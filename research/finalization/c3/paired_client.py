"""Randomized client comparison, same server, previously pinned client source."""

import importlib.util
import json
import random
import sys
import time
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

from fastapi.testclient import TestClient

from backend.core import engine, issue
from backend.main import app
from integrations.agent_team.team import Team
from tests.api.test_sdk_products import Bridge

assert engine.url.database == "ais_c3_t72_test" and engine.url.host == "127.0.0.1"
base = Path(__file__).parent
pins = json.loads((base / "baseline.json").read_text())["sha256"]
tmp = Path(".local/c3-t72") / uuid4().hex
tmp.mkdir()
name = "integrations/agent_team/team.py"
with ZipFile(base.parent / "local/ais-v6-client.zip") as z:
    source = z.read(name)
assert sha256(source).hexdigest() == pins[name]
path = tmp / "before.py"
path.write_bytes(source)
spec = importlib.util.spec_from_file_location("baseline_team", path)
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
rng = random.Random(7216)
rows = []
with TestClient(app) as api:
    for size in (1, 8, 32):
        for trial in range(-1, 30):
            org = uuid4().hex
            manager = issue(org, "manager", ["sync"])
            actor = issue(org, "agent", ["sync"])
            response = api.post(
                "/v1/sync",
                headers={"X-API-Key": manager[1]},
                json={"op": "create_workspace", "request_id": uuid4().hex, "members": [actor[0]]},
            )
            ws = response.raise_for_status().json()["workspace"]
            order = ["before", "after"]
            rng.shuffle(order)
            item = {"size": size, "trial": trial, "order": order}
            for arm in order:
                # Bind only the fields used for reserve/release, no private config persisted.
                from ais_client import Client

                cls = Team if arm == "after" else old.Team
                agent = cls.__new__(cls)
                with Client("http://127.0.0.1", actor[1], transport=Bridge(api)) as client:
                    agent.clients = {"agent": client}
                    agent.workspace = ws
                    agent.names = {actor[0]: "subject"}
                    agent._held = {}
                    agent._seen_epochs = {}
                    names = [f"docs/item{n}.md" for n in range(size)]
                    start = time.perf_counter_ns()
                    receipt = agent.reserve(names)
                    item[arm] = (time.perf_counter_ns() - start) / 1e6
                    assert len(receipt["held"]) == size
                    agent.release(names, epochs=dict(agent._held))
            if trial >= 0:
                rows.append(item)
with (base / (sys.argv[1] + ".json")).open("x") as f:
    json.dump(rows, f, indent=2)
