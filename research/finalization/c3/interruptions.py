"""Deliberate local producer stops. Same trace supplied to two consumers."""

import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from handoffs import DOCS, NODES, classic, hash_dag, recipe, timed

from integrations.transfer.capture import capture, fingerprint, read_file
from integrations.transfer.evidence import policy_digest
from integrations.transfer.resume import resume, run_index


def produce(root, point):
    trace = run_index(root, recipe())
    if point == "pre_trace":
        os._exit(51)
    # This file represents the trusted runner side of the handoff, outside the snapshot.
    with (root.parent / "runner.json").open("x") as f:
        json.dump(trace, f)
        f.flush()
        os.fsync(f.fileno())
    print(fingerprint(trace), flush=True)
    os._exit(52)


def reference(folder, tasks, grant, hashes, trace):
    # Independent hash+DAG+ACL algorithm. Match the same trace to the recipes.
    if not trace or fingerprint(trace) != grant["trace"]:
        return {}
    allowed = {
        k
        for k in grant["allowed"]
        if k in trace
        and trace[k]["complete"] is True
        and fingerprint(tasks[k]) == trace[k]["recipe"]
        and trace[k]["artifact"] == hashes[k][tasks[k]["artifact"]]
    }
    return classic(folder, tasks, allowed, hashes)


def trial(client, root, index, fault, rng):
    folder = root / "snapshot"
    folder.mkdir(parents=True)
    for i, k in enumerate(NODES[:2]):
        (folder / (k + ".md")).write_bytes(
            read_file(Path("docs").resolve(), DOCS[(index + i) % len(DOCS)] + ".md", 2**20)
        )
    (folder / "runtime.txt").write_text(sys.version)
    (folder / "rules.txt").write_text("split unicode whitespace")
    (folder / "index.py").write_bytes(Path("integrations/transfer/resume.py").read_bytes())
    point = "pre_trace" if fault == "pre_trace" else "post_trace"
    start = time.perf_counter_ns()
    proc = subprocess.run(
        [sys.executable, __file__, "produce", str(folder), point],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    producer_ms = (time.perf_counter_ns() - start) / 1e6
    assert proc.returncode == (51 if point == "pre_trace" else 52)
    trace = {} if point == "pre_trace" else json.loads((root / "runner.json").read_text())
    tasks = recipe()
    if fault == "hidden":
        tasks["merge"]["parents"] = ["right"]
    elif fault == "external":
        tasks["merge"]["external"] = True
    plan = {"tasks": tasks, "goal": "resume after interruption"}
    goals = {k: {"weight": 1, "alternatives": [[k]]} for k in tasks}
    before, hash_ms = timed(hash_dag, folder, tasks)
    row, export_ms = timed(lambda: client.transfers.export(capture(folder, plan).manifest))
    grant = {
        "allowed": set(NODES),
        "trace": proc.stdout.strip(),
        "policy": policy_digest(goals, []),
        "transfer": row["id"],
        "revision": row["manifest_sha256"],
    }
    if fault in ("hidden", "input"):
        (folder / "left.md").write_text("updated")
    if fault == "acl":
        grant["allowed"].remove("left")
    if fault == "artifact":
        (folder / "left.index.json").write_text("{}")
    expected = {"ok": set(NODES), "pre_trace": set(), "external": {"left", "right"}}.get(
        fault, {"right"}
    )

    def transfer():
        try:
            return resume(client, folder, plan, trace, lambda: grant, goals, [], 8192, dict)
        except ValueError as e:
            if str(e) != "unattested provenance or changed policy":
                raise
            return {}

    arms = {
        "classic": lambda: classic(folder, tasks, grant["allowed"], before),
        "trace_classic": lambda: reference(folder, tasks, grant, before, trace),
        "transfer": transfer,
    }
    order = list(arms)
    rng.shuffle(order)
    out = {
        "i": index,
        "case": fault,
        "phase": point,
        "exit": proc.returncode,
        "producer_ms": producer_ms,
        "hash_ms": hash_ms,
        "export_ms": export_ms,
        "oracle": sorted(expected),
        "order": order,
    }
    for arm in order:
        data, ms = timed(arms[arm])
        out[arm] = {
            "used": sorted(data),
            "wrong": sorted(data.keys() - expected),
            "missed": sorted(expected - data.keys()),
            "consume_ms": ms,
        }
    return out


def main():
    from ais_client import Client
    from fastapi.testclient import TestClient

    from backend.core import engine, issue
    from backend.main import app
    from tests.api.test_sdk_products import URL, Bridge

    assert engine.url.database == "ais_c3_t72_test" and engine.url.host == "127.0.0.1"
    rng = random.Random(7217)
    cases = ["hidden", "input", "artifact", "ok", "pre_trace", "external", "acl"] * 3
    rng.shuffle(cases)
    base = Path(".local/c3-t72").resolve() / uuid4().hex
    with (
        Path(__file__).with_name(sys.argv[1] + ".jsonl").open("x") as out,
        TestClient(app) as local,
    ):
        for i, case in enumerate(cases):
            key = issue(uuid4().hex, "manager", ["transfers"])[1]
            with Client(URL, key, transport=Bridge(local)) as client:
                print(json.dumps(trial(client, base / str(i), i, case, rng)), file=out, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "produce":
        produce(Path(sys.argv[2]), sys.argv[3])
    else:
        main()
