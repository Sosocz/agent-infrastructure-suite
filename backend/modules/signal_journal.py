"""Signal persistence. The locked legacy resource remains the stable feed header."""

import json

from fastapi import HTTPException

KIND = "signal_v1"
MAX_SEQ = 2**53 - 1
MAX_FACTS = 2048  # RecheckInput's documented maximum distinct facts.


def modern(data):
    return data.get("format") == 2


def head(data):
    return data["head"] if modern(data) else len(data["events"])


def header(ctx, feed, mode=""):
    # mode is chosen by our callers, never by request data.
    row = (
        ctx.sql(
            "SELECT id,kind,version,body FROM resources WHERE org=:org AND kind=:kind AND id=:id"
            + {"": "", "share": " FOR SHARE", "update": " FOR UPDATE"}[mode],
            kind=KIND,
            id=feed,
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "not_found")
    return row


def normalize(ctx, row):
    """Convert a v1 feed under its exclusive header lock; keep the same resource ID."""
    data = row["body"]
    if modern(data):
        return row
    feed = row["id"]
    events, cursors = data["events"], data["cursors"]
    if any(not 0 <= position <= len(events) for position in cursors.values()) or any(
        entry.get("seq") != i for i, entry in enumerate(events, 1)
    ):
        raise HTTPException(500, "signal_migration_inconsistent")
    ctx.sql(
        """INSERT INTO signal_events(org,feed,seq,event_id,kind,received_at_us,publisher,
                fact,previous_version,version,observed_at,ttl_seconds,present,
                coverage_complete,invalidated,previous_publisher)
           SELECT :org,:feed,pos,entry->>'event_id',entry->>'kind',
               (entry->>'received_at_us')::bigint,entry->>'publisher',
               entry->>'fact',entry->>'previous_version',entry->>'version',
               entry->>'observed_at',(entry->>'ttl_seconds')::bigint,
               (entry->>'present')::boolean,(entry->>'coverage_complete')::boolean,
               (entry->>'invalidated')::boolean,entry->>'previous_publisher'
           FROM jsonb_array_elements(cast(:events AS jsonb)) WITH ORDINALITY AS t(entry,pos)
           ORDER BY pos""",
        feed=feed,
        events=json.dumps(events),
    )
    ctx.sql(
        """INSERT INTO signal_latest(org,feed,fact,seq)
           SELECT DISTINCT ON (fact) org,feed,fact,seq FROM signal_events
           WHERE org=:org AND feed=:feed AND fact IS NOT NULL
           ORDER BY fact,seq DESC""",
        feed=feed,
    )
    ctx.sql(
        """INSERT INTO signal_cursors(org,feed,consumer,cursor)
           SELECT :org,:feed,c.key,c.value::bigint FROM jsonb_each_text(cast(:cursors AS jsonb)) c""",
        feed=feed,
        cursors=json.dumps(cursors),
    )
    body = {k: v for k, v in data.items() if k not in ("events", "cursors")}
    ctx.save(row, body | {"format": 2, "head": len(events)})
    return header(ctx, feed, "update")


def event_by_id(ctx, feed, data, event_id):
    if not modern(data):
        return next((e for e in data["events"] if e["event_id"] == event_id), None)
    return ctx.sql(
        """SELECT body FROM signal_event_records WHERE org=:org AND feed=:feed AND event_id=:event_id
           ORDER BY seq LIMIT 1""",
        feed=feed,
        event_id=event_id,
    ).scalar_one_or_none()


def latest_event(ctx, feed, data, fact):
    if not modern(data):
        return next(
            (e for e in reversed(data["events"]) if e["kind"] == "fact" and e["fact"] == fact), None
        )
    return ctx.sql(
        """SELECT e.body FROM signal_latest l JOIN signal_event_records e
           ON (e.org,e.feed,e.seq)=(l.org,l.feed,l.seq)
           WHERE l.org=:org AND l.feed=:feed AND l.fact=:fact""",
        feed=feed,
        fact=fact,
    ).scalar_one_or_none()


def latest_batch(ctx, sources, pairs):
    """Called while every supplied feed header is locked in sorted order."""
    requested = set(pairs)
    results = {}
    modern_pairs = []
    for feed, fact in requested:
        data = sources[feed]
        if modern(data):
            modern_pairs.append({"feed": feed, "fact": fact})
        else:
            results[feed, fact] = latest_event(ctx, feed, data, fact)
    if modern_pairs:
        for feed, fact, body in ctx.sql(
            """SELECT q.feed,q.fact,e.body
               FROM jsonb_to_recordset(cast(:pairs AS jsonb)) AS q(feed text,fact text)
               LEFT JOIN signal_latest l ON l.org=:org AND l.feed=q.feed AND l.fact=q.fact
               LEFT JOIN signal_event_records e ON (e.org,e.feed,e.seq)=(l.org,l.feed,l.seq)""",
            pairs=json.dumps(modern_pairs),
        ):
            results[feed, fact] = body
    return results


def fact_count(ctx, feed, data):
    if not modern(data):
        return len({e["fact"] for e in data["events"] if e["kind"] == "fact"})
    return ctx.sql(
        "SELECT count(*) FROM signal_latest WHERE org=:org AND feed=:feed", feed=feed
    ).scalar_one()


def append(ctx, row, event):
    """The caller holds the exclusive feed header lock. Append and publish head atomically."""
    data, feed = row["body"], row["id"]
    seq = data["head"] + 1
    if seq > MAX_SEQ:
        raise HTTPException(409, "feed_sequence_exhausted")
    if event["seq"] != seq:
        raise HTTPException(500, "signal_sequence_inconsistent")
    fact = event.get("fact")
    ctx.sql(
        """INSERT INTO signal_events(org,feed,seq,event_id,kind,received_at_us,publisher,
                fact,previous_version,version,observed_at,ttl_seconds,present,
                coverage_complete,invalidated,previous_publisher)
           VALUES(:org,:feed,:seq,:event_id,:kind,:received_at_us,:publisher,
                :fact,:previous_version,:version,:observed_at,:ttl_seconds,:present,
                :coverage_complete,:invalidated,:previous_publisher)""",
        feed=feed,
        seq=seq,
        event_id=event["event_id"],
        kind=event["kind"],
        received_at_us=event["received_at_us"],
        publisher=event["publisher"],
        fact=fact,
        previous_version=event.get("previous_version"),
        version=event.get("version"),
        observed_at=event.get("observed_at"),
        ttl_seconds=event.get("ttl_seconds"),
        present=event.get("present"),
        coverage_complete=event.get("coverage_complete"),
        invalidated=event.get("invalidated"),
        previous_publisher=event.get("previous_publisher"),
    )
    if fact is not None:
        ctx.sql(
            """INSERT INTO signal_latest(org,feed,fact,seq) VALUES(:org,:feed,:fact,:seq)
               ON CONFLICT(org,feed,fact) DO UPDATE SET seq=EXCLUDED.seq""",
            feed=feed,
            fact=fact,
            seq=seq,
        )
    ctx.save(row, data | {"head": seq, "publisher": event["publisher"]})


def changes(ctx, feed, after, limit):
    """One statement: cursor, head and page observe the same committed snapshot."""
    result = ctx.sql(
        """WITH state AS (
             SELECT (h.body->>'head')::bigint AS head,coalesce(c.cursor,0) AS cursor
             FROM resources h LEFT JOIN signal_cursors c
               ON c.org=h.org AND c.feed=h.id AND c.consumer=:source
             WHERE h.org=:org AND h.kind=:kind AND h.id=:feed
           ), bounds AS (
             SELECT head,cursor,coalesce(cast(:after AS bigint),cursor) AS start FROM state
           )
           SELECT head,cursor,start,coalesce((
             SELECT jsonb_agg(body ORDER BY seq) FROM (
               SELECT seq,body FROM signal_event_records
               WHERE org=:org AND feed=:feed AND seq>start AND seq<=head
               ORDER BY seq LIMIT :limit
             ) AS page
           ),'[]'::jsonb) AS events FROM bounds""",
        kind=KIND,
        feed=feed,
        after=after,
        limit=limit,
    ).one()
    return result.head, result.cursor, result.start, result.events


def cursor(ctx, feed, data):
    if not modern(data):
        return data["cursors"].get(ctx.source, 0), head(data)
    result = ctx.sql(
        """SELECT coalesce(c.cursor,0),(h.body->>'head')::bigint
           FROM resources h LEFT JOIN signal_cursors c
             ON c.org=h.org AND c.feed=h.id AND c.consumer=:source
           WHERE h.org=:org AND h.kind=:kind AND h.id=:feed""",
        kind=KIND,
        feed=feed,
    ).one()
    return result[0], result[1]


def acknowledge(ctx, feed, cursor):
    # The caller holds a header lock. Concurrent consumers update distinct rows.
    ctx.sql(
        """INSERT INTO signal_cursors(org,feed,consumer,cursor)
           VALUES(:org,:feed,:source,0) ON CONFLICT DO NOTHING""",
        feed=feed,
    )
    current = ctx.sql(
        """SELECT cursor FROM signal_cursors
           WHERE org=:org AND feed=:feed AND consumer=:source FOR UPDATE""",
        feed=feed,
    ).scalar_one()
    if cursor < current:
        raise HTTPException(409, "cursor_backwards")
    if cursor == current:
        ctx.replay = True
        return
    ctx.sql(
        """UPDATE signal_cursors SET cursor=:cursor
           WHERE org=:org AND feed=:feed AND consumer=:source""",
        feed=feed,
        cursor=cursor,
    )


def current_snapshot(ctx, feed):
    """Current facts and head at one statement snapshot, without scanning old events."""
    result = ctx.sql(
        """SELECT (h.body->>'head')::bigint AS head, coalesce((
             SELECT jsonb_agg(e.body) FROM signal_latest l JOIN signal_event_records e
               ON (e.org,e.feed,e.seq)=(l.org,l.feed,l.seq)
             WHERE l.org=h.org AND l.feed=h.id
           ),'[]'::jsonb) AS events
           FROM resources h WHERE h.org=:org AND h.kind=:kind AND h.id=:feed""",
        kind=KIND,
        feed=feed,
    ).one()
    return result.head, result.events


def history(ctx, feed, seq):
    return list(
        ctx.sql(
            """WITH selected AS MATERIALIZED (
               SELECT DISTINCT ON (fact) org,feed,seq FROM signal_events
               WHERE org=:org AND feed=:feed AND fact IS NOT NULL AND seq<=:seq
               ORDER BY fact,seq DESC
           )
           SELECT e.body FROM selected s JOIN signal_event_records e
           ON (e.org,e.feed,e.seq)=(s.org,s.feed,s.seq)""",
            feed=feed,
            seq=seq,
        ).scalars()
    )
