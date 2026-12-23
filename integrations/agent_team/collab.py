"""Measure a real team's collaboration from the server's record (not from the agents' own reports).

    python -m integrations.agent_team.collab .local/agent-team/claude.json [--since ISO]

From the workspace history (messages are server-timestamped, ordered by `seq`):
- reply delay: for each message from A, the time until the addressee (or, for a broadcast, each
  other member) next sends a message; reported per responder;
- message counts by sender and kind (hand-offs, review requests, alerts);
- tasks: states, epochs above 1 (a task changed owner), live reservations;
- from the agents' metrics files next to the configuration: refused reservations and refused
  edits (conflicts avoided), and characters injected (see cost.py).
"""

import argparse
import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from integrations.agent_team.cost import load, summarize
from integrations.agent_team.team import Team


def history(team, since=None):
    out, after = [], 0
    while True:
        page = team.client().sync_read_messages(team.workspace, after=after)
        rows = page.get("messages", [])
        if not rows:
            break
        out += rows
        after = rows[-1]["seq"]
        if len(rows) < 100:
            break
    if since:
        start = datetime.fromisoformat(since)
        start = start if start.tzinfo else start.astimezone()
        out = [m for m in out if datetime.fromisoformat(m["recorded_at"]) >= start]
    return out


def reply_delays(team, messages):
    members = set(team.directory)
    delays = defaultdict(list)
    for i, m in enumerate(messages):
        author = team._who(m["sender"])
        targets = {team._who(m["to"])} if m.get("to") else members - {author}
        for later in messages[i + 1 :]:
            who = team._who(later["sender"])
            if who in targets:
                t0 = datetime.fromisoformat(m["recorded_at"])
                delays[who].append(
                    (datetime.fromisoformat(later["recorded_at"]) - t0).total_seconds()
                )
                targets.discard(who)
            if not targets:
                break
    return {
        who: {
            "replies": len(v),
            "median_s": round(statistics.median(v), 1),
            "max_s": round(max(v), 1),
        }
        for who, v in delays.items()
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("config")
    cli.add_argument("--since")
    args = cli.parse_args()
    team = Team(args.config)
    messages = history(team, args.since)
    tasks = team.tasks()["tasks"]
    rows = load(Path(args.config).parent, args.since)
    report = {
        # Only what the caller may read: direct messages between two other members are excluded.
        "scope": "visible_to_caller",
        "messages": len(messages),
        "by_sender": dict(Counter(team._who(m["sender"]) for m in messages)),
        "by_kind": dict(Counter(m.get("kind", "note") for m in messages)),
        "reply_delay": reply_delays(team, messages),
        "tasks": dict(Counter(t["state"] for t in tasks)),
        "tasks_that_changed_owner": sum(1 for t in tasks if t["epoch"] > 1),
        "live_reservations": len(team.reservations()["reservations"]),
        "reservations_refused": sum(1 for r in rows if r["channel"] == "conflict"),
        "edits_refused": sum(1 for r in rows if r["name"] == "PreToolUse"),
        "context_cost": summarize(rows),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
