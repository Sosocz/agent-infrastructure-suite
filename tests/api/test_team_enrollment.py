import json
from uuid import uuid4

import pytest
from ais_client import APIError, Client
from fastapi import HTTPException

from integrations.agent_team.enroll import enroll
from tests.api.test_agent_team import crew  # noqa: F401
from tests.api.test_sdk_products import transport  # noqa: F401


def test_local_enrollment_preserves_sync_and_limits_grant(db, crew, transport):  # noqa: F811
    owner, peer = crew["claude"], crew["codex1"]
    org = json.loads(owner.path.read_text(encoding="utf-8"))["organization"]
    owner.send("old broadcast")
    owner.send("old private", to="codex1")
    owner.add_task("T-keep", "preserve this task")
    owner.reserve(["coord/keep.md"])
    before = owner.client().sync_members(owner.workspace)
    name = "agent_" + uuid4().hex[:12]
    with db.begin() as conn:
        with pytest.raises(HTTPException) as missing:
            enroll(conn, org, uuid4().hex, name)
        assert missing.value.status_code == 404
    with db.begin() as conn:
        kid, key = enroll(conn, org, owner.workspace, name)
    with pytest.raises(ValueError, match="already exists"), db.begin() as conn:
        enroll(conn, org, owner.workspace, name)

    newcomer = Client(owner.url, key, transport=transport)
    after = newcomer.sync_members(owner.workspace)
    assert {m["member"] for m in after["members"]} == {m["member"] for m in before["members"]} | {
        kid
    }
    prior = ["old broadcast", "new task T-keep: preserve this task"]
    assert [m["text"] for m in newcomer.sync_inbox(owner.workspace)["messages"]] == prior
    assert owner.reservations()["reservations"][0]["resource"] == "coord/keep.md"
    assert owner.client().sync_task_status(owner.workspace, "T-keep")["state"] == "ready"

    newcomer.sync("send_message", workspace=owner.workspace, request_id="hello", text="new agent")
    assert any(m["sender"] == kid for m in peer.inbox()["messages"])
    peer.send("reply", to=name)
    assert peer.directory[name]["agent"] == kid
    assert [m["text"] for m in newcomer.sync_inbox(owner.workspace)["messages"]] == prior + [
        "reply"
    ]
    with pytest.raises(APIError) as forbidden:
        newcomer.sync("create_workspace", request_id="forbidden", members=[])
    assert forbidden.value.status == 403
    response = transport.client.get("/v1/topology/" + "a" * 64, headers={"X-API-Key": key})
    assert response.status_code == 403
    assert response.json()["detail"] == "module_forbidden"
