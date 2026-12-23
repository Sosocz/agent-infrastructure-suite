"""Additional integration after source freeze. Use pytest with repository conftest."""

import subprocess
from uuid import uuid4

import pytest
from ais_client import Client

from integrations.transfer.capture import capture, fingerprint
from integrations.transfer.evidence import policy_digest
from integrations.transfer.resume import resume_index, run_index
from tests.api.test_capture import BASE
from tests.api.test_sdk_products import URL, transport  # noqa:F401
from tests.conftest import db  # noqa:F401


def test_new_reader_and_git_index(transport, tmp_path):  # noqa:F811
    from backend.core import issue

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)

    git("init", "-q")
    for path in ["calc.py", "rule.txt", "tool.txt", "left.txt", "right.txt"]:
        (tmp_path / path).write_text("one two")
        git("add", "--", path)
    tasks = {
        k: dict(BASE, inputs=[k + ".txt"], artifact=k + ".index.json") for k in ("left", "right")
    }
    trace = run_index(tmp_path, tasks, git=True)
    plan = {"goal": "aggregate", "tasks": tasks}
    goals = {k: {"weight": 1, "alternatives": [[k]]} for k in tasks}
    org = uuid4().hex
    with Client(URL, issue(org, "manager", ["transfers"])[1], transport=transport) as first:
        row = first.transfers.export(capture(tmp_path, plan, git=True).manifest)
    grant = {
        "allowed": set(tasks),
        "revision": row["manifest_sha256"],
        "transfer": row["id"],
        "policy": policy_digest(goals, []),
        "trace": fingerprint(trace),
    }
    with Client(URL, issue(org, "manager", ["transfers"])[1], transport=transport) as second:

        def finish():
            return resume_index(
                second, tmp_path, plan, trace, lambda: grant, goals, [], 8192, git=True
            )

        assert finish() == {"sources": 2, "words": 4, "indexes": ["left", "right"]}
        (tmp_path / "left.txt").write_text("index only")
        git("add", "--", "left.txt")
        (tmp_path / "left.txt").write_text("one two")
        assert finish() == {"sources": 1, "words": 2, "indexes": ["right"]}
        grant["allowed"] = set()
        with pytest.raises(ValueError):
            finish()
