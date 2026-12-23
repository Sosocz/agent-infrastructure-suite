"""Lifecycle observations on disposable identities in a single test workspace."""

from tests.api.test_sync_team import team  # noqa: F401
from tests.independent.test_release_v6 import expire


def test_retired_key_history_and_orphan_lease(team, db):  # noqa: F811
    from backend.core import revoke

    ws = team.ws
    team("a", "send_message", workspace=ws, to=team.id["b"], text="archived")
    lease = {"workspace": ws, "resources": ["case.txt"]}
    epoch = team("a", "reserve", **lease)["held"][0]["epoch"]
    assert revoke(team.id["a"])
    team("a", f"/{ws}/inbox", code=401)
    team("b", "reserve", **lease, code=409)
    expire(db, team, "case.txt")
    assert team("b", "reserve", **lease)["held"][0]["epoch"] == epoch + 1
    assert [m["text"] for m in team("b", f"/{ws}/messages")["messages"]] == ["archived"]
    assert not team("c", f"/{ws}/messages")["messages"]
