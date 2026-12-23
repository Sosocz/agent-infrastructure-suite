from uuid import uuid4

import pytest
from ais_client import Client

from integrations.transfer.capture import capture, read_file
from tests.api.test_capture import BASE
from tests.api.test_sdk_products import URL, transport  # noqa:F401


def test_changed_effect_classification_and_topology(tmp_path, transport):  # noqa:F811
    from backend.core import issue

    for name in ("calc.py", "rule.txt", "tool.txt", "a", "b"):
        (tmp_path / name).write_text(name)

    def snap(effect, parents=()):
        a = dict(BASE, artifact="a", external=effect)
        if effect is None:
            del a["external"]
        return capture(
            tmp_path,
            {
                "goal": "demo",
                "tasks": {"a": a, "b": dict(BASE, artifact="b", parents=list(parents))},
            },
        )

    _, key = issue(uuid4().hex, "manager", ["transfers"])
    with Client(URL, key, transport=transport) as client:
        for old, new in [(True, False), (False, True), (False, None)]:
            ticket = client.transfers.export(snap(old).manifest)
            state = snap(new).revalidate(client, ticket["id"], ["a", "b"])
            assert state["reusable"] == ["b"]
        with pytest.raises(ValueError, match="scope changed"):
            snap(False, ["a"]).revalidate(client, ticket["id"], ["a", "b"])


def test_file_policy(tmp_path):
    with pytest.raises(ValueError, match="unsafe"):
        read_file(tmp_path, "secret.pem", 128)
    (tmp_path / "file").write_bytes(b"123")
    with pytest.raises(ValueError):
        read_file(tmp_path, "file", 2)
