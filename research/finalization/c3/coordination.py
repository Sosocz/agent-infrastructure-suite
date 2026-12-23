"""Compare local exclusive files, transactional registry and Sync on the same work."""

import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.core import Context, engine, issue
from backend.main import app
from backend.modules import sync

assert engine.url.database == "ais_c3_t72_test" and engine.url.host == "127.0.0.1"
rng = random.Random(7216)
root = Path(".local/c3-t72") / uuid4().hex
root.mkdir()
clock = time.perf_counter_ns


@contextmanager
def tx(org, source):
    with engine.begin() as conn:
        ctx = Context(conn, org, source, "agent", ["sync"])
        ctx.sql("SELECT set_config('suite.org',:org,true)")
        yield ctx


def race(n):
    org, workspace = uuid4().hex, uuid4().hex
    workers = [issue(org, "agent", ["sync"])[0] for _ in range(n)]
    gate = Barrier(n, timeout=30)

    def take(i):
        names = ["one", "two"]
        if i % 2:
            names.reverse()
        gate.wait()
        start = clock()
        try:
            with tx(org, workers[i]) as ctx:
                sync.reserve(
                    ctx,
                    sync.Reserve(
                        op="reserve", request_id=uuid4().hex, workspace=workspace, resources=names
                    ),
                )
            state = "held"
        except HTTPException as error:
            assert error.detail == "reserved"
            state = "conflict"
        return state, start, clock()

    with ThreadPoolExecutor(n) as pool:
        timings = list(pool.map(take, range(n)))
    assert sum(r[0] == "held" for r in timings) == 1
    return {
        "workers": n,
        "results": timings,
        "elapsed_ms": (max(r[2] for r in timings) - min(r[1] for r in timings)) / 1e6,
    }


def pair(i, api, pool):
    org = uuid4().hex
    people = [issue(org, "agent", ["sync"]) for _ in range(2)]
    owner = issue(org, "manager", ["sync"])

    def http(person, op, **kw):
        headers = {"X-API-Key": person[1]}
        if op == "inbox":
            return (
                api.get("/v1/sync/" + workspace + "/inbox", headers=headers)
                .raise_for_status()
                .json()
            )
        response = api.post(
            "/v1/sync", headers=headers, json={"op": op, "request_id": uuid4().hex, **kw}
        )
        if op == "reserve" and response.status_code == 409:
            assert response.json()["detail"] == "reserved"
            return None
        return response.raise_for_status().json()

    workspace = http(owner, "create_workspace", members=[p[0] for p in people])["workspace"]
    name = f"hash{i}"
    arms = ["coord", "registry", "sync"]
    rng.shuffle(arms)
    doc = Path("docs") / (["accounts", "quickstart", "concepts", "mcp", "sdks"][i % 5] + ".md")
    oracle = sha256(doc.read_bytes()).hexdigest()
    result = {"task": name, "doc": doc.name, "oracle": oracle, "order": arms}
    for arm in arms:
        gate = Barrier(2, timeout=15)

        def contender(person, gate=gate, arm=arm):
            gate.wait()
            if arm == "coord":
                try:
                    (root / name).mkdir()
                    return True
                except FileExistsError:
                    return False
            if arm == "registry":
                with tx(org, person[0]) as ctx:
                    return (
                        ctx.sql(
                            """INSERT INTO resources(org,kind,id,body)
                    VALUES (:org,'c3_lock',:id,jsonb_build_object('owner',cast(:source as text)))
                    ON CONFLICT DO NOTHING""",
                            id=name,
                        ).rowcount
                        == 1
                    )
            return bool(http(person, "reserve", workspace=workspace, resources=[name]))

        start = clock()
        flags = list(pool.map(contender, people))
        lock = clock()
        assert sum(flags) == 1
        winner = people[flags.index(True)]
        reader = people[flags.index(False)]
        digest = sha256(doc.read_bytes()).hexdigest()
        if arm == "coord":
            out = root / name / "message"
            out.write_text(digest)
            payload = out.read_text()
            (root / name / "ack").write_text(payload)
            ack = (root / name / "ack").read_text() == oracle
        if arm == "registry":
            with tx(org, winner[0]) as ctx:
                ctx.sql(
                    """UPDATE resources SET body=body||jsonb_build_object('msg',cast(:msg as text))
                WHERE org=:org AND kind='c3_lock' AND id=:id AND body->>'owner'=:source""",
                    id=name,
                    msg=digest,
                )
            with tx(org, reader[0]) as ctx:
                payload = ctx.sql(
                    "SELECT body->>'msg' FROM resources WHERE org=:org AND kind='c3_lock' AND id=:id",
                    id=name,
                ).scalar_one()
            with tx(org, reader[0]) as ctx:
                ack = (
                    ctx.sql(
                        """UPDATE resources SET body=body||jsonb_build_object('ack',cast(:source as text))
                  WHERE org=:org AND kind='c3_lock' AND id=:id AND body->>'msg'=:msg""",
                        id=name,
                        msg=payload,
                    ).rowcount
                    == 1
                )
        if arm == "sync":
            http(winner, "send_message", workspace=workspace, to=reader[0], text=digest)
            (message,) = http(reader, "inbox")["messages"]
            payload = message["text"]
            http(reader, "ack", workspace=workspace, seq=message["seq"])
            ack = http(reader, "inbox")["cursor"] == message["seq"]
        result[arm] = {
            "lock_ms": (lock - start) / 1e6,
            "ms": (clock() - start) / 1e6,
            "ack": ack,
            "matches": payload == oracle,
            "duplicates": sum(flags) - 1,
            "conflicts": flags.count(False),
        }
    return result


with Path(__file__).with_name(sys.argv[1] + ".jsonl").open("x") as output:
    with TestClient(app) as api, ThreadPoolExecutor(2) as pool:
        pair(-1, api, pool)
        for i in range(20):
            print(json.dumps(pair(i, api, pool)), file=output, flush=True)
    for n in (2, 8, 16, 32):
        for run in range(5):
            print(json.dumps(race(n) | {"trial": run}), file=output, flush=True)
