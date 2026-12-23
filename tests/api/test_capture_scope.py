from uuid import uuid4

from ais_client import Client

from integrations.transfer.capture import capture
from tests.api.test_capture import BASE
from tests.api.test_sdk_products import URL, transport  # noqa:F401


def test_pending_authorization_cannot_expand_checkpoint(tmp_path, transport):  # noqa:F811
    from backend.core import issue

    for name in ("calc.py", "rule.txt", "tool.txt", "a.txt"):
        (tmp_path / name).write_text(name, encoding="utf-8")
    plan = {
        "goal": "review",
        "tasks": {"a": dict(BASE, artifact="a.txt"), "pending": dict(BASE, parents=["a"])},
    }
    snap = capture(tmp_path, plan)
    _, key = issue(uuid4().hex, "manager", ["transfers"])
    with Client(URL, key, transport=transport) as client:
        prior = client.transfers.export(snap.manifest)
        result = snap.revalidate(client, prior["id"], ["a", "pending"])
        assert result["reusable"] == ["a"]
        assert result["plan"]["ready"] == ["pending"]
