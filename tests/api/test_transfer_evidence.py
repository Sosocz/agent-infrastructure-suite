import sys
from hashlib import sha256
from uuid import uuid4

import pytest
from ais_client import APIError, Client

from integrations.transfer.capture import capture
from integrations.transfer.evidence import policy_digest, prepare, select
from tests.api.test_capture import BASE
from tests.api.test_sdk_products import URL, transport  # noqa:F401


@pytest.mark.parametrize("without_solver", [False, True])
def test_selection_known_reference(monkeypatch, without_solver):
    if without_solver:
        monkeypatch.setitem(sys.modules, "ortools.sat.python", None)
    result = select(
        {"a": 3, "b": 3, "c": 5},
        {"g": 10, "h": 10},
        {"g": [{"a", "b"}, {"c"}], "h": [{"a", "b"}]},
        [],
        6,
    )
    assert (result["weight"], result["bytes"], result["selected"]) == (20, 6, ["a", "b"])


@pytest.mark.parametrize("without_solver", [False, True])
def test_selection_preserves_mandatory_iterator(monkeypatch, without_solver):
    if without_solver:
        monkeypatch.setitem(sys.modules, "ortools.sat.python", None)
    args = ({"x": 5, "a": 5}, {"g": 5}, {"g": [{"a"}]})
    expected = select(*args, ["x"], 5)
    assert select(*args, iter(["x"]), 5) == expected
    assert expected["selected"] == ["x"]
    assert expected["weight"] == 0


def test_integrity_on_real_transfer(transport, tmp_path):  # noqa:F811
    from backend.core import issue

    tasks = {k: dict(BASE, artifact=k + ".txt") for k in ("rule", "a", "b", "external")}
    tasks["b"]["parents"] = ["a"]
    tasks["external"]["external"] = True
    plan = {"goal": "evidence", "tasks": tasks}
    for path in ("rule.txt", "calc.py", "tool.txt", "a.txt", "b.txt", "external.txt"):
        (tmp_path / path).write_text(path)
    saved = capture(tmp_path, plan)
    _, key = issue(uuid4().hex, "manager", ["transfers"])
    _, foreign = issue(uuid4().hex, "manager", ["transfers"])
    goals = {"goal": {"weight": 4, "alternatives": [["b"], ["external"]]}}
    with (
        Client(URL, key, transport=transport) as client,
        Client(URL, foreign, transport=transport) as other,
    ):
        row = client.transfers.import_(saved.manifest, {})
        ticket, revision = row["id"], row["manifest_sha256"]
        args = (saved, list(tasks), goals, ["rule"])
        packet = prepare(client, ticket, revision, *args, 8192)
        assert len(packet.lines) == packet.selection["bytes"]
        assert packet.selection["selected"] == ["a", "b", "rule"]
        claims = {k: sha256(saved.contents[k]).hexdigest() for k in ("a", "b")}
        binding = {
            "response_scope": packet.scope_id,
            "current_policy_digest": policy_digest(goals, ["rule"]),
        }
        policy = binding["current_policy_digest"]
        observed = {"rule": [], "a": [], "b": ["a"]}
        snapshot = packet.consume(client, saved, lambda: observed, current_policy_digest=policy)
        with pytest.raises(ValueError, match="dependencies"):
            packet.consume(
                client, saved, lambda: observed | {"a": ["hidden"]}, current_policy_digest=policy
            )
        with pytest.raises(ValueError, match="unavailable"):
            packet.consume(
                client, saved, lambda: observed | {"a": None}, current_policy_digest=policy
            )
        assert snapshot["b"] == saved.contents["b"]
        answers = iter([observed, {"rule": [], "b": ["a"]}])
        with pytest.raises(ValueError, match="unavailable"):
            packet.consume(client, saved, lambda: next(answers), current_policy_digest=policy)
        with pytest.raises(ValueError, match="scope"):
            packet.consume(client, saved, lambda: tasks, current_policy_digest="old")
        for field in binding:
            assert (
                packet.check(
                    client, saved, list(tasks), "goal", claims, **(binding | {field: "0" * 64})
                )
                == "unknown"
            )
        assert packet.check(client, saved, list(tasks), "goal", claims, **binding) == "documented"
        for wrong in (
            {"b": claims["b"]},
            claims | {"a": "0" * 64},
            claims | {"external": "0" * 64},
            {},
        ):
            assert packet.check(client, saved, list(tasks), "goal", wrong, **binding) == "unknown"
        assert packet.check(client, saved, ["a", "b"], "goal", claims, **binding) == "unknown"
        with pytest.raises(ValueError, match="revision"):
            prepare(client, ticket, "0" * 64, *args, 8192)
        with pytest.raises(APIError):
            packet.check(other, saved, list(tasks), "goal", claims, **binding)
        small = prepare(client, ticket, revision, *args, 0)
        assert small.selection["status"] == "infeasible" and small.lines == b""
        altered = capture(tmp_path, plan | {"goal": "different"})
        assert packet.check(client, altered, list(tasks), "goal", claims, **binding) == "unknown"
        (tmp_path / "a.txt").write_text("changed")
        fresh = capture(tmp_path, plan)
        assert packet.check(client, fresh, list(tasks), "goal", claims, **binding) == "unknown"
        assert (
            prepare(client, ticket, revision, fresh, list(tasks), goals, ["rule"], 8192).selection[
                "covered"
            ]
            == []
        )
