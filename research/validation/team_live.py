"""T43. Aggregate event metadata for this local workspace, never message or credential contents."""

import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from integrations.agent_team.cost import load, summarize


def collect():
    folder = Path(".local/agent-team")
    # Read public IDs only. The encrypted credential blob is never unsealed.
    config = json.loads((folder / "codex1.json").read_text(encoding="utf-8"))
    names = {v: name for name, ids in config["directory"].items() for v in ids.values()}
    url = make_url(Path(".local/team-url").read_text().strip())
    if url.database != "suite_team" or url.host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("local team database required")
    start = datetime.fromisoformat("2026-12-15T17:01:00+00:00")
    engine = create_engine(url, hide_parameters=True)
    with engine.connect() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        end = conn.scalar(text("SELECT now()"))
        org = conn.scalar(
            text("SELECT org FROM api_keys WHERE id=:key AND NOT revoked"),
            {"key": config["directory"]["codex1"]["agent"]},
        )
        if not org:
            raise ValueError("no active team")
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        events = conn.execute(
            text("""
            SELECT seq,source,op,recorded_at,receipt->>'to' AS recipient,
                receipt->>'kind' AS kind,receipt->>'seq' AS cursor
            FROM sync_events WHERE org=:org AND workspace=:ws AND recorded_at BETWEEN :start AND :end
            ORDER BY seq"""),
            {"org": org, "ws": config["workspace"], "start": start, "end": end},
        ).all()
        conn.rollback()
    direct = [e for e in events if e.op == "send_message" and e.recipient]
    delays = []
    for msg in direct:
        ack = next(
            (
                x
                for x in events
                if x.op == "ack"
                and x.source == msg.recipient
                and int(x.cursor) >= msg.seq
                and x.recorded_at >= msg.recorded_at
            ),
            None,
        )
        if ack:
            delays.append(round((ack.recorded_at - msg.recorded_at).total_seconds(), 3))
    rows = [r for r in load(folder) if start <= datetime.fromisoformat(r["at"]) <= end]
    first = {}
    for row in rows:
        at = datetime.fromisoformat(row["at"])
        for seq in row.get("delivered", []):
            key = (row["agent"], seq)
            first[key] = min(first.get(key, at), at)
    deliveries = [
        round((first[names[m.recipient], m.seq] - m.recorded_at).total_seconds(), 3)
        for m in direct
        if (names[m.recipient], m.seq) in first
    ]
    return {
        "start": start.isoformat(),
        "direct_first_logged_delivery_seconds": deliveries,
        "recorded_reservation_conflicts": sum(r["channel"] == "conflict" for r in rows),
        "end": end.isoformat(),
        "committed": dict(Counter(e.op for e in events)),
        "messages_by_sender": dict(
            Counter(names[e.source] for e in events if e.op == "send_message")
        ),
        "direct_messages": len(direct),
        "direct_acked": len(delays),
        "direct_ack_median_seconds": median(delays) if delays else None,
        "direct_ack_delays_seconds": delays,
        "handoff_messages": sum(e.kind == "handoff" for e in events),
        "recorded_denied_paths": sum(r.get("denied") or 0 for r in rows),
        "channel_estimates": summarize(rows),
    }


if __name__ == "__main__":
    data = collect()
    print(json.dumps(data, indent=2))
    Path(__file__).with_suffix(".json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )
