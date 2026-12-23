"""The English documentation's code blocks run as printed against the real API (in process)."""

import re
from functools import partial
from pathlib import Path
from uuid import uuid4

import ais_client
import pytest
from fastapi.testclient import TestClient

from tests.api.test_sdk_products import Bridge

DOCS = Path(__file__).resolve().parents[2] / "docs"


def python_blocks(name):
    return re.findall(r"```python\n(.*?)```", (DOCS / name).read_text(encoding="utf-8"), re.DOTALL)


@pytest.fixture
def sdk(db, monkeypatch):
    monkeypatch.setenv("AIS_DEV_MODE", "1")
    from backend.main import app

    with TestClient(app) as client:
        bridge = Bridge(client)
        monkeypatch.setattr(ais_client, "Client", partial(ais_client.Client, transport=bridge))
        monkeypatch.setattr(
            ais_client, "AccountClient", partial(ais_client.AccountClient, transport=bridge)
        )
        yield


def test_quickstart_runs_as_printed(sdk):
    blocks = python_blocks("quickstart.md")
    assert len(blocks) == 4
    code = "\n".join(blocks).replace("dev@example.com", f"docs-{uuid4().hex[:10]}@example.test")
    scope = {"API_URL": "http://127.0.0.1"}
    exec(compile(code, "docs/quickstart.md", "exec"), scope)  # noqa: S102 - our own docs
    assert scope["report"]["decision"] == "reject"


def test_mcp_guide_runs_as_printed(sdk, monkeypatch, tmp_path):
    from backend.admin import run

    tmp_path.chmod(0o700)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(tmp_path))
    monkeypatch.setenv("AIS_SIGNING_RING", uuid4().hex)
    run(["signing-key", "init"])
    blocks = python_blocks("mcp.md")
    assert len(blocks) == 4
    code = "\n".join(blocks)
    for name in ("ada", "bob"):
        code = code.replace(f"{name}@example.com", f"{name}-{uuid4().hex[:10]}@example.test")
    scope = {"API_URL": "http://127.0.0.1"}
    exec(compile(code, "docs/mcp.md", "exec"), scope)  # noqa: S102 - our own docs
    assert scope["decision"]["decision"] == "reject"
    from ais_client.verify import verify_certificate_offline

    claims = verify_certificate_offline(
        scope["certificate"],
        run(["trust-export", scope["org"]]),
        organization=scope["org"],
        job_id=scope["mission"]["id"],
        scope=scope["mission"]["scope"],
    )["claims"]
    assert claims["decision"] == "reject"


def test_correctable_knowledge_guide_runs_as_printed(sdk):
    from backend.core import issue

    org, modules = uuid4().hex, ("audit", "knowledge", "datasets")
    scope = {"API_URL": "http://127.0.0.1"}
    scope["MANAGER_KEY"], scope["APPROVER_KEY"] = (issue(org, "manager", modules)[1] for _ in "ab")
    scope["OBSERVER_ID"], scope["OBSERVER_KEY"] = issue(org, "observer", modules)
    scope["AGENT_ID"] = issue(org, "agent", modules)[0]
    blocks = python_blocks("correctable-knowledge.md")
    assert len(blocks) == 8
    exec(compile("\n".join(blocks), "docs/correctable-knowledge.md", "exec"), scope)  # noqa: S102
    assert (scope["before"]["status"], scope["before"]["current"]) == ("supported", True)
    assert not scope["stale"]["current"]
    assert (scope["after"]["status"], scope["after"]["current"]) == ("contradicted", True)
    assert scope["answer"]["status"] == "agreed"
    assert scope["content"] == scope["sheet"] and scope["report"]["replica"] == "origin"
    assert [k["id"] for k in scope["packed"]["kept"]] == ["bolt"]
    assert "respondents" in scope["release"]["statistics"]
    assert abs(scope["total"]["statistics"]["patients"] - 400) < 100


def test_api_reference_is_current():
    from scripts.api_docs import render

    assert (DOCS / "api-reference.md").read_text(encoding="utf-8") == render()
