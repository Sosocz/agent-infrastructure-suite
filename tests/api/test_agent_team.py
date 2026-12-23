"""The agent-team integration end to end: real account API, Agent Sync and PostgreSQL."""

import io
import json
import os
import threading
from pathlib import Path
from uuid import uuid4

import pytest
from ais_client import APIError

from integrations.agent_team import hook, server
from integrations.agent_team.provision import provision
from integrations.agent_team.secret import unseal
from integrations.agent_team.team import Team, TeamError
from tests.api.test_sdk_products import transport  # noqa: F401 - fixture


@pytest.fixture
def crew(transport, tmp_path):  # noqa: F811
    journals = {n: str(tmp_path / f"{n}.md") for n in ("claude", "codex1", "codex2")}
    provision(
        "http://127.0.0.1",
        list(journals),
        tmp_path,
        journals=journals,
        transport=transport,
        domain=uuid4().hex + ".invalid",
    )
    return {n: Team(tmp_path / f"{n}.json", transport=transport) for n in journals}


def test_hook_cursor_tracks_only_visible_page(crew):
    a, b = crew["codex1"], crew["codex2"]
    for i in range(12):
        a.send(f"notice-{i}", to="codex2")
    event = {"hook_event_name": "UserPromptSubmit"}
    first = hook.respond(event, b)["hookSpecificOutput"]["additionalContext"]
    second = hook.respond(event, b)["hookSpecificOutput"]["additionalContext"]
    assert "notice-10" not in first and "notice-10" in second and "notice-11" in second
    assert b.inbox()["unread"] == 12
    assert hook.respond(event, b) is None


def test_messages_hooks_and_journal(crew, monkeypatch):
    claude, codex1, codex2 = crew["claude"], crew["codex1"], crew["codex2"]
    claude.send("please review T36", to="codex1", kind="review_request", task="T36")
    claude.send("V5 directives are in AGENTS.md")
    box = codex1.inbox()
    assert box["unread"] == 2
    assert [(m["from"], m.get("to_name")) for m in box["messages"]] == [
        ("claude", "codex1"),
        ("claude", None),
    ]
    assert codex2.inbox()["unread"] == 1  # the direct message is private
    assert "@codex1 (review_request, T36) : please review T36" in Path(claude.journal).read_text(
        encoding="utf-8"
    )

    context = hook.respond({"hook_event_name": "UserPromptSubmit"}, codex1)
    text = context["hookSpecificOutput"]["additionalContext"]
    assert "from claude to you [review_request task=T36]" in text and "team_ack" in text
    # Shown once: the next prompt does not pay for the same text again, a new session does.
    assert hook.respond({"hook_event_name": "UserPromptSubmit"}, codex1) is None
    assert hook.respond({"hook_event_name": "SessionStart"}, codex1)
    claude.send("one more", to="codex1")
    again = hook.respond({"hook_event_name": "UserPromptSubmit"}, codex1)
    assert again["hookSpecificOutput"]["additionalContext"].count("\n- seq") == 1
    assert hook.respond({"hook_event_name": "Stop"}, codex1) is None  # opt-in only
    monkeypatch.setenv("AIS_TEAM_STOP_BLOCK", "1")
    blocked = hook.respond({"hook_event_name": "Stop"}, codex1)
    assert blocked["decision"] == "block" and "please review T36" in blocked["reason"]
    assert "V5 directives" not in blocked["reason"]  # broadcasts never block a stop
    assert hook.respond({"hook_event_name": "Stop", "stop_hook_active": True}, codex1) is None

    codex1.ack(codex1.inbox()["messages"][-1]["seq"])
    assert codex1.inbox()["unread"] == 0
    assert hook.respond({"hook_event_name": "UserPromptSubmit"}, codex1) is None


def test_reservations_prevent_concurrent_edits(crew):
    claude, codex1 = crew["claude"], crew["codex1"]
    claude.reserve(["backend\\modules\\sync.py", "./docs/mcp.md"], minutes=5, purpose="T36")
    with pytest.raises(TeamError, match="'owner': 'claude'"):
        codex1.reserve(["docs/mcp.md", "docs/other.md"])
    held = {r["resource"]: r["owner_name"] for r in codex1.reservations()["reservations"]}
    assert held == {"backend/modules/sync.py": "claude", "docs/mcp.md": "claude"}
    claude.release(["docs/mcp.md"], epochs={"docs/mcp.md": 1})
    assert codex1.reserve(["docs/mcp.md"])["held"][0]["epoch"] == 2


def test_task_handoff_review_and_resume(crew):
    claude, codex1, codex2 = crew["claude"], crew["codex1"], crew["codex2"]
    claude.add_task("T99", "write the team guide")
    codex1.claim("T99")
    codex1.reserve(["docs/agent-team.md"])
    # codex1 reaches its usage limit: it hands everything to codex2 before stopping.
    report = codex1.handoff("codex2", "usage limit, resume T99 from docs/agent-team.md")
    assert report == {
        "released_tasks": ["T99"],
        "failed": [],
        "released_paths": ["docs/agent-team.md"],
    }
    states = codex2.members()["agents"]
    assert states["codex1"]["stated"]["status"] == "limited"
    assert codex2.inbox()["messages"][-1]["kind"] == "handoff"

    lease = codex2.claim("T99")
    assert lease["epoch"] == 2
    with pytest.raises(TeamError):
        codex1.submit("T99", "late result")  # no claim left locally
    codex2.reserve(["docs/agent-team.md"])
    codex2.submit("T99", "guide written")
    codex2.request_review("T99", "claude")
    with pytest.raises(APIError, match="self_review"):
        codex2.review("T99", "approve")
    claude.review("T99", "approve", "clear")
    assert {t["task"]: t["state"] for t in claude.tasks()["tasks"]}["T99"] == "reviewed"
    resumed = codex2.resume()
    assert resumed["leases"] == [] and resumed["unread"] >= 1
    assert [r["resource"] for r in resumed["reservations"]] == ["docs/agent-team.md"]


def test_mcp_server_tools_and_channel_push(crew):
    codex2 = crew["codex2"]
    tools = server.handle(codex2, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = {t["name"] for t in tools["result"]["tools"]}
    assert {"team_inbox", "team_reserve", "team_handoff", "team_resume"} <= names
    init = server.handle(codex2, {"id": 0, "method": "initialize", "params": {}}, channel=True)
    assert init["result"]["capabilities"]["experimental"] == {"claude/channel": {}}
    crew["claude"].send("ping codex2", to="codex2")
    reply = server.handle(
        codex2,
        {"id": 2, "method": "tools/call", "params": {"name": "team_inbox", "arguments": {}}},
    )
    assert reply["result"]["structuredContent"]["unread"] == 1
    bad = server.handle(
        codex2,
        {
            "id": 3,
            "method": "tools/call",
            "params": {"name": "team_send", "arguments": {"text": "x", "to": "nobody"}},
        },
    )
    assert bad["result"]["isError"]

    out = io.StringIO()
    stop = threading.Event()
    pusher = threading.Thread(
        target=server.push_loop, args=(codex2, server.Writer(out), stop, 0.05), daemon=True
    )
    pusher.start()
    stop.wait(0.5)
    stop.set()
    pusher.join()
    pushed = [json.loads(line) for line in out.getvalue().splitlines()]
    assert len(pushed) == 1  # once per message, not once per poll
    assert pushed[0]["method"] == "notifications/claude/channel"
    assert pushed[0]["params"]["meta"]["sender"] == "claude"
    assert codex2.inbox()["unread"] == 1  # pushing never acknowledges


@pytest.mark.skipif(os.name != "nt", reason="DPAPI is Windows only")
def test_keys_are_sealed_at_rest(crew):
    path = crew["claude"].path
    raw = path.read_text(encoding="utf-8")
    assert "ais_" not in raw and '"keys"' not in raw and "password" not in raw
    assert json.loads(raw)["sealed"]["scheme"] == "dpapi-current-user"
    # The blob is bound to the agent's name: relabelled for another agent, it does not open.
    forged = json.loads(raw) | {"name": "codex1"}
    with pytest.raises(OSError):
        unseal(forged)
    # The team object of the fixture was built from this sealed file.
    assert sorted(crew["claude"].clients) == ["agent", "manager", "reviewer"]


@pytest.mark.skipif(os.name != "nt", reason="Windows path folding")
def test_windows_reservation_spelling(crew, tmp_path, monkeypatch):
    a, b = crew["claude"], crew["codex1"]
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    a._op("reserve", resources=["Docs/OLD.md"], lease_seconds=60)
    with pytest.raises(TeamError):
        b.reserve(["docs/old.md"])
    event = {
        "hook_event_name": "PreToolUse",
        "cwd": str(tmp_path),
        "tool_name": "Edit",
        "tool_input": {"file_path": "DOCS/Old.MD"},
    }
    assert hook.respond(event, b)["hookSpecificOutput"]["permissionDecision"] == "deny"
    a.release(["docs/OLD.md"], epochs={"Docs/OLD.md": 1})
    assert b.reserve(["DOCS/Old.md"])["held"][0]["resource"] == "docs/old.md"
    with pytest.raises(TeamError):
        a.reserve(["Docs/OLD.MD"])
    b.release(["docs/OLD.md"], epochs={"docs/old.md": 1})


def test_pre_tool_use_refuses_edits_of_a_teammates_paths(crew, monkeypatch, tmp_path):
    claude, codex1 = crew["claude"], crew["codex1"]
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    claude.reserve(["backend/modules/sync.py"], purpose="T36")
    edit = {
        "hook_event_name": "PreToolUse",
        "cwd": str(tmp_path),
        "tool_name": "Edit",
        "tool_input": {"file_path": str(tmp_path / "backend" / "modules" / "sync.py")},
    }
    denied = hook.respond(edit, codex1)["hookSpecificOutput"]
    assert denied["permissionDecision"] == "deny"
    assert (
        "reserved by claude" in denied["permissionDecisionReason"]
        and "(T36)" in denied["permissionDecisionReason"]
    )
    assert hook.respond(edit, claude) is None  # the holder edits freely
    patch = "*** Begin Patch\n*** Update File: backend/modules/sync.py\n@@\n-a\n+b\n*** End Patch"
    codex_edit = edit | {"tool_name": "apply_patch", "tool_input": {"command": patch}}
    assert hook.respond(codex_edit, codex1)["hookSpecificOutput"]["permissionDecision"] == "deny"
    raw_edit = codex_edit | {"tool_input": patch}
    assert hook.respond(raw_edit, codex1)["hookSpecificOutput"]["permissionDecision"] == "deny"
    other = edit | {"tool_input": {"file_path": str(tmp_path / "docs" / "free.md")}}
    assert hook.respond(other, codex1) is None
    claude.reserve(["docs/free"], purpose="directory")
    nested = edit | {"tool_input": {"file_path": str(tmp_path / "docs/free/note.md")}}
    assert hook.respond(nested, codex1)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert hook.respond(other, codex1) is None
    outside = edit | {"tool_input": {"file_path": str(tmp_path.parent / "elsewhere.py")}}
    assert hook.respond(outside, codex1) is None
    monkeypatch.setenv("AIS_TEAM_REQUIRE_RESERVATION", "1")
    assert hook.respond(nested, claude) is None
    assert (
        "Reserve docs/free.md"
        in hook.respond(other, codex1)["hookSpecificOutput"]["permissionDecisionReason"]
    )
    metrics = [json.loads(x) for x in codex1.metrics_path.read_text().splitlines()]
    assert {m["name"] for m in metrics} >= {"PreToolUse"}
    from integrations.agent_team.cost import load, summarize

    totals = summarize(load(codex1.path.parent))["codex1"]
    assert totals["buckets"]["hook_guard"]["calls"] >= 2 and totals["total_chars"] > 0
