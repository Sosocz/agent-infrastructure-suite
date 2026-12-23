"""Coordination cost: what the team channel put into each agent's context.

    python -m integrations.agent_team.cost .local/agent-team [--since 2026-12-15T15:00]

Reads `<agent>.metrics.jsonl`, written by the hooks and the MCP server, and sums characters per
agent and per channel: session overhead (server instructions and tool schemas, paid once per
session), hook injections, tool calls (arguments) and tool results. Characters are measured;
tokens are an approximation (characters / 4, a common rule of thumb for English text, not a
tokenizer) and are labelled as such. Exact tokens come from the clients' own usage reports.
"""

import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

CHARS_PER_TOKEN = 4


def _instant(text):
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.astimezone()  # naive = local time


def load(folder, since=None):
    since = _instant(since) if since else None
    rows = []
    for path in sorted(Path(folder).glob("*.metrics.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if not since or _instant(row["at"]) >= since:
                rows.append(row)
    return rows


def summarize(rows):
    agents = defaultdict(lambda: defaultdict(lambda: {"calls": 0, "chars": 0}))
    for r in rows:
        if r["channel"] == "mcp" and r["name"] in ("initialize", "tools/list"):
            bucket = "session_overhead"
        elif r["channel"] == "mcp":
            bucket = "tool_calls"
        else:
            bucket = r["channel"] + ("_guard" if r["name"] == "PreToolUse" else "")
        entry = agents[r["agent"]][bucket]
        entry["calls"] += 1
        entry["chars"] += r["chars_in"] + r["chars_out"]
    out = {}
    for agent, buckets in agents.items():
        total = sum(b["chars"] for b in buckets.values())
        out[agent] = {
            "buckets": {k: dict(v) for k, v in buckets.items()},
            "total_chars": total,
            "approx_tokens": round(total / CHARS_PER_TOKEN),
        }
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder")
    cli.add_argument("--since")
    args = cli.parse_args()
    print(json.dumps(summarize(load(args.folder, args.since)), indent=2))


if __name__ == "__main__":
    main()
