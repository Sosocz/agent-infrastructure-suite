"""Local process handoffs and a separate blinded fixture challenge. Run from repository root."""

import json
import random
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from integrations.transfer.capture import FIELDS, capture, fingerprint, read_file
from integrations.transfer.evidence import policy_digest
from integrations.transfer.resume import resume, run_index

DOCS = [
    "accounts",
    "agent-team",
    "analysis-capabilities",
    "api-reference",
    "certification",
    "concepts",
    "distribution",
    "mcp",
    "observer-separation",
    "quickstart",
    "references",
    "sdks",
]
SEED = 7216
NODES = ("left", "right", "merge")


def timed(fn, *args):
    start = time.perf_counter_ns()
    result = fn(*args)
    return result, (time.perf_counter_ns() - start) / 1e6


def recipe():
    return {
        k: {
            "parents": ["left", "right"] if k == "merge" else [],
            "artifact": k + ".index.json",
            "inputs": [] if k == "merge" else [k + ".md"],
            "tool": ["runtime.txt"],
            "rule": ["rules.txt"],
            "code": ["index.py"],
            "configuration": [],
            "parameters": [],
            "external": False,
            "deterministic": True,
        }
        for k in NODES
    }


def hash_dag(folder, tasks):
    return {
        k: {
            label: sha256(read_file(folder, label, 2**20)).hexdigest()
            for label in [v["artifact"], *(x for f in FIELDS for x in v[f])]
        }
        for k, v in tasks.items()
    }


def classic(folder, tasks, allowed, before):
    from graphlib import TopologicalSorter

    accepted = {}
    for k in TopologicalSorter({k: v["parents"] for k, v in tasks.items()}).static_order():
        row = tasks[k]
        if k not in allowed or row["external"] or not set(row["parents"]) <= accepted.keys():
            continue
        data = {p: read_file(folder, p, 2**20) for p in before[k]}
        if all(sha256(data[p]).hexdigest() == digest for p, digest in before[k].items()):
            accepted[k] = data[row["artifact"]]
    return accepted


def trial(folder, client, rng, label, index, http, model):
    folder.mkdir()
    real = label == "docs"
    docs = [DOCS[index], DOCS[(index + 1) % len(DOCS)]] if real else []
    for i, k in enumerate(NODES[:2]):
        raw = (
            read_file(Path("docs").resolve(), docs[i] + ".md", 2**20) if real else b"example words"
        )
        (folder / (k + ".md")).write_bytes(raw)
    (folder / "runtime.txt").write_text(sys.version)
    (folder / "rules.txt").write_text("split unicode whitespace")
    (folder / "index.py").write_bytes(Path("integrations/transfer/resume.py").read_bytes())
    # Producer exits before aggregation. No shared Python objects or live file handles.
    if real:
        raw, runner_ms = timed(
            subprocess.check_output, [sys.executable, __file__, "produce", str(folder)]
        )
        trace = json.loads(raw)
    else:
        trace, runner_ms = timed(run_index, folder, recipe())
    tasks = recipe()
    if label == "hidden":
        tasks["merge"]["parents"] = ["right"]
    if label == "incomplete":
        trace.pop("merge")
    plan = {"tasks": tasks, "goal": "corpus word count"}
    goals = {k: {"weight": 1, "alternatives": [[k]]} for k in NODES}
    order = ["classic", "transfer"]
    rng.shuffle(order)
    out = {"case": label, "docs": docs, "runner_ms": runner_ms, "order": order}

    def start():
        row = client.transfers.export(capture(folder, plan).manifest)
        return {
            "transfer": row["id"],
            "revision": row["manifest_sha256"],
            "policy": policy_digest(goals, []),
            "trace": fingerprint(trace),
            "allowed": set(NODES),
        }

    for arm in order:
        if arm == "classic":
            before, ms = timed(hash_dag, folder, tasks)
        else:
            grant, ms = timed(start)
        out[arm] = {"capture_ms": ms}
    expected = set(NODES)
    if label in ("hidden", "input", "acl", "artifact"):
        expected = {"right"}
        if label == "acl":
            grant["allowed"].remove("left")
        else:
            path = "left.index.json" if label == "artifact" else "left.md"
            (folder / path).write_text("{}" if label == "artifact" else "changed")
    if label == "incomplete":
        expected.remove("merge")
    out["oracle"] = sorted(expected)

    def predict(data):
        # Both arms use the same compact context and task. No label or reference answer.
        counts = {}
        for value in data.values():
            counts.update(json.loads(value))
        text = json.dumps(counts, sort_keys=True)
        if real:
            truth = {
                k + ".md": len((folder / (k + ".md")).read_text("utf8").split()) for k in NODES[:2]
            }
            assert counts == truth
        return text

    contexts = {}
    for arm in order:
        if arm == "classic":
            content, ms = timed(classic, folder, tasks, grant["allowed"], before)
        else:
            content, ms = timed(
                resume, client, folder, plan, trace, lambda: grant, goals, [], 8192, dict
            )
        contexts[arm] = predict(content)
        out[arm].update(
            consume_ms=ms,
            total_ms=out[arm]["capture_ms"] + ms,
            used=sorted(content),
            false_reuse=sorted(content.keys() - expected),
            missed=sorted(expected - content.keys()),
        )
    if real:
        assert contexts["classic"] == contexts["transfer"]
        for arm in order:
            prompt = (
                "Give the sum of these document word counts as JSON with only the integer field total. "
                + contexts[arm]
            )

            def ask(prompt=prompt):
                return (
                    http.post(
                        "/api/chat",
                        json={
                            "model": model,
                            "stream": False,
                            "think": False,
                            "format": "json",
                            "keep_alive": "2m",
                            "options": {
                                "temperature": 0,
                                "seed": SEED,
                                "num_predict": 42,
                                "num_ctx": 2048,
                            },
                            "messages": [{"role": "user", "content": prompt}],
                        },
                    )
                    .raise_for_status()
                    .json()
                )

            r, latency = timed(ask)
            try:
                guess = json.loads(r["message"]["content"])["total"]
            except (KeyError, ValueError, TypeError):
                guess = None
            out[arm].update(
                prompt=r.get("prompt_eval_count"),
                completion=r.get("eval_count"),
                model_ms=latency,
                correct=guess == sum(json.loads(contexts[arm]).values()),
            )
    return out


def main():
    from ais_client import Client
    from fastapi.testclient import TestClient

    from backend.core import engine, issue
    from backend.main import app
    from demos.local_agent import ollama, require_local
    from tests.api.test_sdk_products import URL, Bridge

    assert engine.url.host == "127.0.0.1" and engine.url.database == "ais_c3_t72_test"
    root = Path(".local/c3-t72").resolve() / uuid4().hex
    root.mkdir()
    model = sys.argv[1]
    rng = random.Random(SEED)
    challenges = ["ok", "input", "hidden", "acl", "artifact", "incomplete"] * 5
    rng.shuffle(challenges)
    with (
        Path(__file__).with_name(sys.argv[2] + ".jsonl").open("x") as stream,
        TestClient(app) as local,
        ollama() as (http, models),
    ):
        require_local(model, models)
        for i, label in enumerate(["docs"] * len(DOCS) + challenges):
            key = issue(uuid4().hex, "manager", ["transfers"])[1]
            with Client(URL, key, transport=Bridge(local)) as client:
                item = trial(root / str(i), client, rng, label, i, http, model)
            print(
                json.dumps(item | {"model": model if label == "docs" else None, "index": i}),
                file=stream,
                flush=True,
            )
            print(i, label, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "produce":
        print(json.dumps(run_index(Path(sys.argv[2]), recipe())))
    else:
        main()
