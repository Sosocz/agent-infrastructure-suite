"""T72-C2. Transfer must hand the consumer a currently authorized ancestor-closed subset."""

from copy import deepcopy
from itertools import product
from uuid import uuid4

import pytest
from ais_client import Client

from integrations.transfer.capture import capture, fingerprint
from integrations.transfer.evidence import policy_digest
from integrations.transfer.resume import resume, run_index
from tests.api.test_capture import BASE
from tests.api.test_sdk_products import URL, transport  # noqa: F401


def test_all_permissions_over_diamond_and_disconnected_branch(transport, tmp_path):  # noqa: F811
    from backend.core import issue

    parents = {"a": [], "b": ["a"], "c": ["a"], "d": ["b", "c"], "e": []}
    # Independent explicit transitive closure, including the node itself.
    required = {"a": "a", "b": "ab", "c": "ac", "d": "abcd", "e": "e"}
    for label in ["rule.txt", "calc.py", "tool.txt"] + [k + ".txt" for k in parents]:
        (tmp_path / label).write_text("content " + label, encoding="utf-8")
    tasks = {
        k: dict(BASE, artifact=k + ".index.json", inputs=[k + ".txt"], parents=values)
        for k, values in parents.items()
    }
    plan = {"goal": "index", "tasks": tasks}
    trace = run_index(tmp_path, deepcopy(tasks))
    goals = {k: {"weight": 1, "alternatives": [[k]]} for k in tasks}
    original = capture(tmp_path, plan)
    _, key = issue(uuid4().hex, "manager", ["transfers"])
    with Client(URL, key, transport=transport) as client:
        receipt = client.transfers.export(original.manifest)
        grant = {
            "transfer": receipt["id"],
            "revision": receipt["manifest_sha256"],
            "policy": policy_digest(goals, []),
            "trace": fingerprint(trace),
        }

        def check(allowed, invalid=()):
            expected = {k for k, ids in required.items() if set(ids) <= allowed - set(invalid)}
            calls = []

            def executor(data):
                calls.append(dict(data))
                with pytest.raises(TypeError):
                    data["a"] = b"changed"
                return set(data)

            def deliver():
                return resume(
                    client,
                    tmp_path,
                    plan,
                    trace,
                    lambda: grant | {"allowed": allowed},
                    goals,
                    [],
                    8192,
                    executor,
                )

            if expected:
                assert deliver() == expected
                assert calls == [{k: original.contents[k] for k in expected}]
            else:
                with pytest.raises(ValueError, match="no eligible evidence"):
                    deliver()
                assert not calls

        for mask in product((False, True), repeat=len(tasks)):
            check({k for k, enabled in zip(tasks, mask, strict=True) if enabled})
        (tmp_path / "b.txt").write_text("revised", encoding="utf-8")
        check(set(tasks), "b")
        (tmp_path / "a.txt").write_text("revised", encoding="utf-8")
        check(set(tasks), "ab")
