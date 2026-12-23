"""Separate labelled synthetic challenge. The consumer sees no scenario label."""

import json
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from uuid import uuid4

from ais_client import Client
from fastapi.testclient import TestClient

from backend.core import engine, issue
from backend.engines.audit import ppr_certifies
from backend.main import app
from integrations.transfer.capture import capture
from integrations.transfer.evidence import policy_digest, prepare
from tests.api.test_capture import BASE
from tests.api.test_sdk_products import URL, Bridge


def decide(client, packet, current, observations, policy):
    try:
        evidence = packet.consume(
            client, current, observations.__next__, current_policy_digest=policy
        )
    except ValueError as exc:
        return str(exc)
    return "used" if evidence else "unknown"


def challenge(client, folder):
    rng = Random(8652)
    labels = [
        "valid",
        "hidden_reported",
        "hidden_unobserved",
        "acl_removed",
        "contradiction",
        "changed",
    ] * 5
    rng.shuffle(labels)
    result = []
    for label in labels:
        a, b = [str(x) for x in rng.sample(range(10000), 2)]
        tasks = {a: BASE | {"artifact": "a.txt"}, b: BASE | {"artifact": "b.txt", "parents": [a]}}
        for name in ("a.txt", "b.txt", "rule.txt", "calc.py", "tool.txt"):
            (folder / name).write_text(str(rng.random()))
        snapshot = capture(folder, {"goal": "reuse", "tasks": tasks})
        row = client.transfers.import_(snapshot.manifest, {})
        goals = {"proof": {"weight": 1, "alternatives": [[b]]}}
        packet = prepare(
            client, row["id"], row["manifest_sha256"], snapshot, list(tasks), goals, [], 8192
        )
        assert set(packet.hashes) == set(tasks)
        observed = {a: [], b: [a]}
        latest = deepcopy(observed)
        if label == "hidden_reported":
            latest[a] = ["additional_source"]
        if label == "acl_removed":
            del latest[a]
        if label == "contradiction":
            latest[a] = None
        if label == "changed":
            snapshot.contents[a] = b"changed"
        verdict = decide(
            client, packet, snapshot, iter([observed, latest]), policy_digest(goals, [])
        )
        result.append({"label": label, "verdict": verdict, "expected_reuse": label == "valid"})
    return result


assert engine.url.host == "127.0.0.1" and engine.url.database.endswith("_test")
key = issue(uuid4().hex, "manager", ["transfers"])[1]
with (
    TemporaryDirectory() as work,
    TestClient(app) as local,
    Client(URL, key, transport=Bridge(local)) as client,
):
    decisions = challenge(client, Path(work))
# Same genuinely defective population. All fifteen bad items share a missed feature.
imperfect = {}
order = list(range(100))
Random(8652).shuffle(order)
for name, detected in (("correct", set(range(15))), ("blind", set())):
    defects = 0
    for t, k in enumerate(order, 1):
        defects += k in detected
        state = ppr_certifies(100, 10, Fraction(1, 20), t, defects)
        if state != "continue":
            imperfect[name] = {"checked": t, "state": state, "true_defects": 15}
            break
with Path(__file__).with_name("witnesses.json").open("x") as output:
    json.dump({"transfer": decisions, "audit": imperfect}, output, indent=2)
