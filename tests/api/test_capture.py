import shutil
import subprocess
from uuid import uuid4

import pytest
from ais_client import Client

from integrations.transfer.capture import capture
from tests.api.test_sdk_products import URL, transport  # noqa:F401

BASE = {
    "parents": [],
    "inputs": [],
    "code": ["calc.py"],
    "tool": ["tool.txt"],
    "parameters": [],
    "configuration": [],
    "rule": ["rule.txt"],
    "deterministic": True,
    "external": False,
}


@pytest.mark.parametrize(
    ("tasks", "reason"),
    [
        ({"child": {"parents": ["absent"]}}, "missing parent absent for child"),
        (
            {"child": {"parents": ["p"], "artifact": "child.txt"}, "p": {"parents": []}},
            "incomplete parent p for completed task child",
        ),
        ({"p": {"parents": ["p"]}}, "cycle"),
    ],
)
def test_invalid_checkpoint_precedes_file_reads(tmp_path, tasks, reason):
    with pytest.raises(ValueError, match=reason):
        capture(tmp_path, {"goal": "resume", "tasks": tasks})


def test_transitive_invalidation_preserves_independent_branch(transport, tmp_path):  # noqa:F811
    from backend.core import issue

    for path in ["calc.py", "tool.txt", "rule.txt", "value.txt", "source.txt"]:
        (tmp_path / path).write_text(path)
    tasks = {
        key: dict(BASE, artifact="value.txt", parents=parents)
        for key, parents in {"a": [], "b": ["a"], "c": ["b"], "d": []}.items()
    }
    tasks["a"]["inputs"] = ["source.txt"]
    tasks["next"] = {"parents": ["c", "d"], "external": False}
    plan = {"goal": "partial resume", "tasks": tasks}
    saved = capture(tmp_path, plan)
    _, credential = issue(uuid4().hex, "manager", ["transfers"])
    with Client(URL, credential, transport=transport) as client:
        transfer = client.transfers.import_(
            saved.manifest, {k: saved.contents[k] for k in ("c", "d")}
        )
        (tmp_path / "source.txt").write_text("new input")
        state = capture(tmp_path, plan).revalidate(client, transfer["id"], ["a", "b", "c", "d"])
        assert state["reusable"] == ["d"]
        assert state["revalidate"] == ["a", "b", "c", "next"]
        assert state["plan"]["ready"] == ["a"]
        tasks["next"] = dict(BASE, artifact="value.txt", parents=["c", "d"])
        later = capture(tmp_path, plan).revalidate(client, transfer["id"], list(tasks))
        assert later["reusable"] == ["d"]
        assert "next" in later["plan"]["remaining"]


PLAN = {
    "goal": "continue",
    "tasks": {
        "a": dict(BASE, artifact="a.txt"),
        "b": dict(BASE, artifact="b.txt", parents=["a"]),
        "send": dict(BASE, artifact="sent.txt", external=True),
        "next": {"parents": ["b", "send"], "external": False},
    },
}


@pytest.mark.parametrize("git", [False, True])
def test_two_clients(transport, tmp_path, git):  # noqa:F811
    from backend.core import issue

    for name in ("calc.py", "tool.txt", "rule.txt", "a.txt", "b.txt", "sent.txt"):
        (tmp_path / name).write_text(name, encoding="utf-8")
    if git:
        if not shutil.which("git"):
            pytest.skip("Git unavailable")
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        subprocess.run(
            ["git", "add", "--", "calc.py", "rule.txt", "tool.txt"], cwd=tmp_path, check=True
        )
    org = uuid4().hex

    def client():
        _, key = issue(org, "manager", ["transfers"])
        return Client(URL, key, transport=transport)

    first, second = client(), client()
    frozen = capture(tmp_path, PLAN, git=git)
    ticket = first.transfers.export(frozen.manifest)
    wire = second.transfers.get(ticket["id"])["manifest"]
    restored = second.transfers.import_(wire, {"b": b"b.txt", "send": b"sent.txt"})

    def check():
        return capture(tmp_path, PLAN, git=git).revalidate(
            second, restored["id"], ["a", "b", "send"]
        )

    assert check()["reusable"] == ["a", "b"]
    assert check()["manual"] == ["send"]
    for change in ({"goal": "other"}, {"constraints": ["new"]}):
        with pytest.raises(ValueError, match="scope changed"):
            capture(tmp_path, PLAN | change, git=git).revalidate(second, restored["id"], ["a"])
    (tmp_path / "b.txt").write_bytes(b"edited")
    assert check()["reusable"] == ["a"]
    (tmp_path / "b.txt").write_bytes(b"b.txt")
    (tmp_path / "rule.txt").write_bytes(b"changed")
    assert check()["reusable"] == []
    with pytest.raises(ValueError):
        capture(tmp_path, {"goal": "x", "tasks": {"x": dict(BASE, artifact="../file")}})
