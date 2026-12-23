"""Check T43 direct message acknowledgement times using an independent read-only SQL join."""

import json
from datetime import datetime
from pathlib import Path
from statistics import median

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def verify():
    report = json.loads(Path(__file__).with_name("team_live.json").read_text(encoding="utf-8"))
    conf = json.loads(Path(".local/agent-team/codex2.json").read_text(encoding="utf-8"))
    url = make_url(Path(".local/team-url").read_text().strip())
    if url.database != "suite_team" or url.host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("local team database required")
    with create_engine(url, hide_parameters=True).connect() as conn:
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        org = conn.scalar(
            text("SELECT org FROM api_keys WHERE id=:key AND NOT revoked"),
            {"key": conf["directory"]["codex2"]["agent"]},
        )
        if not org:
            raise ValueError("inactive team")
        conn.execute(text("SELECT set_config('suite.org',:org,true)"), {"org": org})
        query = text("""
            WITH windowed AS (
              SELECT seq, source, op, recorded_at, receipt->>'to' recipient, receipt->>'seq' cursor
              FROM sync_events WHERE org=:org AND workspace=:ws AND recorded_at BETWEEN :start AND :end
            )
            SELECT extract(epoch FROM min(a.recorded_at)-m.recorded_at)
            FROM windowed m LEFT JOIN windowed a ON a.op='ack' AND a.seq>m.seq
              AND a.source=m.recipient AND a.cursor::bigint>=m.seq
            WHERE m.op='send_message' AND m.recipient IS NOT NULL
            GROUP BY m.seq,m.recorded_at ORDER BY m.seq
        """)
        rows = list(
            conn.scalars(
                query,
                {
                    "org": org,
                    "ws": conf["workspace"],
                    "start": datetime.fromisoformat(report["start"]),
                    "end": datetime.fromisoformat(report["end"]),
                },
            )
        )
    delays = [round(float(d), 3) for d in rows if d is not None]
    if (
        len(rows) != report["direct_messages"]
        or delays != report["direct_ack_delays_seconds"]
        or len(delays) != report["direct_acked"]
        or (median(delays) if delays else None) != report["direct_ack_median_seconds"]
    ):
        raise ValueError("snapshot mismatch")
    return {"direct": len(rows), "acked": len(delays), "pending": len(rows) - len(delays)}


if __name__ == "__main__":
    print(verify())
