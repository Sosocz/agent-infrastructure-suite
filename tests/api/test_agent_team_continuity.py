import os
import subprocess
from uuid import uuid4

import pytest
from ais_client import APIError

from integrations.agent_team import hook
from integrations.agent_team.team import TeamError
from tests.api.test_agent_team import crew  # noqa: F401
from tests.api.test_sdk_products import transport  # noqa: F401


def test_delayed_receipt_cannot_downgrade_local_epoch(crew):  # noqa: F811
    worker = crew["codex1"]
    first = uuid4().hex
    receipt = worker.reserve(["doc"], request_id=first)
    worker.reserve(["doc"], epochs={"doc": 1})
    assert worker.reserve(["doc"], request_id=first) == receipt
    assert worker._held == {"doc": 2}
    with pytest.raises(APIError):
        worker.release(["doc"], epochs={"doc": 1})
    worker.release(["doc"], epochs={"doc": 2})
    assert worker.reserve(["doc"], request_id=first) == receipt
    assert not worker._held


@pytest.mark.skipif(os.name != "nt", reason="Windows junction")
def test_junction_alias_and_hook(crew, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    (tmp_path / "docs").mkdir()
    subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", "alias", "docs"], cwd=tmp_path, check=True
    )
    a, b = crew["claude"], crew["codex1"]
    a.reserve(["docs/x.md"])
    event = {"tool_name": "Edit", "cwd": str(tmp_path), "tool_input": {"file_path": "alias/X.md"}}
    assert hook.guard(event, b)["hookSpecificOutput"]["permissionDecision"] == "deny"
    with pytest.raises(TeamError):
        b.reserve(["alias/X.md"])


def test_old_instance_cannot_submit_under_replacement_claim(crew, transport):  # noqa: F811
    from integrations.agent_team.team import Team

    crew["claude"].add_task("T72", "interrupted worker")
    original = crew["codex1"]
    original.claim("T72")
    replacement = Team(original.path, transport=transport)
    replacement.release_task("T72")
    current = replacement.claim("T72")
    assert current["epoch"] == 2
    with pytest.raises((APIError, TeamError)):
        original.submit("T72", "old work")
    assert "T72" in original.resume()["claims_no_longer_held"]
    replacement.submit("T72", "current work")
