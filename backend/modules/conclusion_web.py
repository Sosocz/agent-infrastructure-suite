"""Durable web of revisable conclusions over Signal facts.

Corrections reach only what they change: a refresh reads the facts that moved since the last
one or whose validity lapsed, re-evaluates their direct dependents, and continues past a claim
only when its verdict or statements changed. Every verdict change is journaled as a notice for
consumers with their own cursor. The web header lock serializes writers of one web, and reads
share it so that one answer never mixes two states. Feeds are read under shared locks in id order, after the header.
"""

import json
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, model_validator

from backend.core import Tenant
from backend.engines import conclusions as engine
from backend.engines.recheck import RecheckFact
from backend.modules import signal, signal_journal
from backend.modules.certification import digest
from backend.modules.pulse import EPOCH, time_us
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/audit/web", tags=["Audit"])
KIND = "conclusion_web_v1"
MAX_BRANCHES = 8
MAX_FEEDS = 32
Weight = Annotated[int, Field(strict=True, ge=1, le=10**9)]


class WebSpec(Input):
    request_id: Id
    feeds: list[Digest] = Field(min_length=1, max_length=MAX_FEEDS)

    @model_validator(mode="after")
    def distinct_feeds(self):
        if len(set(self.feeds)) != len(self.feeds):
            raise ValueError("duplicate_feed")
        return self


class Conclusion(engine.Rule):
    request_id: Id
    claim: Id
    branch: Id = "main"
    previous_revision: Annotated[int, Field(strict=True, ge=1)] | None = None
    # Loss if dependents act on a wrong answer, and cost of re-establishing it. Caller units.
    weight: Weight = 1
    cost: Weight = 1


class Withdrawal(Input):
    request_id: Id
    claim: Id
    branch: Id = "main"
    previous_revision: Annotated[int, Field(strict=True, ge=1)]
    reason: Id


class NoticeAck(Input):
    cursor: Annotated[int, Field(strict=True, ge=0)]


def header(ctx, web, mode=""):
    row = (
        ctx.sql(
            "SELECT id,kind,version,body FROM resources WHERE org=:org AND kind=:kind AND id=:id"
            + {"": "", "update": " FOR UPDATE", "share": " FOR SHARE"}[mode],
            kind=KIND,
            id=web,
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "not_found")
    return row


@router.post("")
def create(spec: WebSpec, ctx: Tenant) -> dict[str, Any]:
    """Open a web on existing Signal feeds of this organization."""
    ctx.allow("manager")
    ident = digest([KIND, ctx.org, ctx.source, spec.request_id])
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:t,0))", t=KIND + ident)
    previous = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id", kind=KIND, id=ident
    ).scalar_one_or_none()
    if previous:
        if previous["spec"] != spec.model_dump():
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return previous["receipt"]
    for feed in sorted(spec.feeds):
        signal_journal.normalize(ctx, signal_journal.header(ctx, feed, "update"))
    receipt = {"id": ident, "feeds": sorted(spec.feeds), "can_execute": False}
    ctx.create(KIND, {"spec": spec.model_dump(), "receipt": receipt, "head": 0}, id=ident)
    for feed in sorted(spec.feeds):
        ctx.sql(
            "INSERT INTO web_feeds(org,web,feed,cursor,publisher) VALUES(:org,:web,:feed,0,NULL)",
            web=ident,
            feed=feed,
        )
    settle_feeds(ctx, ident, lock_feeds(ctx, ident))
    return receipt


def describe(event, publisher, now):
    """State of a source fact now, and the next instant at which time alone can change it."""
    if event is None:
        return {"seq": 0, "version": None, "state": "missing", "next_us": None}
    fact = RecheckFact.model_validate({k: event[k] for k in signal.FIELDS})
    state, following = fact.state(now), None
    # Integers: observed_at plus a long validity can exceed the range of datetime.
    observed_us = (fact.observed_at - EPOCH) // timedelta(microseconds=1)
    if state == "future":
        following = observed_us
    elif state in ("present", "absent", "incomplete"):
        following = observed_us + fact.ttl_seconds * 1_000_000
    if event["publisher"] != publisher:
        state = "authority_changed" if publisher else "authority_unavailable"
    return {
        "seq": event["seq"],
        "version": event["version"],
        "state": state,
        "next_us": following,
    }


def active_publishers(ctx, publishers):
    return set(
        ctx.sql(
            """SELECT id FROM api_keys WHERE org=:org AND id=ANY(:ids) AND role='observer'
               AND NOT revoked AND 'audit'=ANY(modules)""",
            ids=sorted(publishers),
        ).scalars()
    )


def lock_feeds(ctx, web):
    """{feed: {cursor, known publisher, head, usable publisher}} under shared feed locks."""
    rows = {
        r["feed"]: dict(r)
        for r in ctx.sql(
            "SELECT feed,cursor,publisher FROM web_feeds WHERE org=:org AND web=:web", web=web
        ).mappings()
    }
    bodies = dict(
        ctx.sql(
            """SELECT id,body FROM resources WHERE org=:org AND kind=:kind AND id=ANY(:ids)
               ORDER BY id FOR SHARE""",
            kind=signal.KIND,
            ids=sorted(rows),
        ).all()
    )
    active = active_publishers(ctx, {b["publisher"] for b in bodies.values()})
    for feed, row in rows.items():
        publisher = bodies[feed]["publisher"]
        row["head"] = bodies[feed]["head"]
        row["current"] = publisher if publisher in active else None
    return rows


def settle_feeds(ctx, web, feeds):
    for feed, row in sorted(feeds.items()):
        ctx.sql(
            """UPDATE web_feeds SET cursor=:cursor,publisher=:publisher
               WHERE org=:org AND web=:web AND feed=:feed""",
            web=web,
            feed=feed,
            cursor=row["head"],
            publisher=row["current"],
        )


def write_facts(ctx, web, rows):
    """Upsert observed facts. Returns the keys whose state or version changed."""
    if not rows:
        return []
    return [
        f"f {feed} {fact}"
        for feed, fact in ctx.sql(
            """WITH given AS (
                 SELECT * FROM jsonb_to_recordset(cast(:rows AS jsonb))
                   AS t(feed text,fact text,seq bigint,version text,state text,next_us bigint)
               ), before AS (
                 SELECT f.feed,f.fact,f.state,f.version FROM web_facts f JOIN given g
                   ON g.feed=f.feed AND g.fact=f.fact WHERE f.org=:org AND f.web=:web
               ), written AS (
                 INSERT INTO web_facts(org,web,feed,fact,seq,version,state,next_us)
                 SELECT :org,:web,feed,fact,seq,version,state,next_us FROM given
                 ON CONFLICT(org,web,feed,fact) DO UPDATE SET seq=EXCLUDED.seq,
                   version=EXCLUDED.version,state=EXCLUDED.state,next_us=EXCLUDED.next_us
                 RETURNING 1
               )
               SELECT g.feed,g.fact FROM given g LEFT JOIN before b
                 ON b.feed=g.feed AND b.fact=g.fact
               WHERE b.feed IS NULL OR (b.state,b.version) IS DISTINCT FROM (g.state,g.version)""",
            web=web,
            rows=json.dumps(rows),
        ).all()
    ]


def read_facts(ctx, feeds, pairs, now):
    events = signal_journal.latest_batch(ctx, {f: {"format": 2} for f, _ in pairs}, pairs)
    return [
        {"feed": f, "fact": n} | describe(events[f, n], feeds[f]["current"], now)
        for f, n in sorted(pairs)
    ]


def propagate(ctx, web, body, dirty, cause, at):
    """Re-evaluate `dirty` branches, then only the dependents of claims that changed.

    Claims are visited by increasing rank and every parent has a strictly smaller rank, so
    each branch is evaluated at most once per call and always from final parent values.
    """
    pending = {}
    for claim, branch in dirty:
        pending.setdefault(claim, set()).add(branch)
    ranks, evaluated, changed, batches = {}, 0, [], 0
    while pending:
        unknown = [c for c in pending if c not in ranks]
        if unknown:
            ranks.update(
                ctx.sql(
                    "SELECT claim,rank FROM web_claims WHERE org=:org AND web=:web AND claim=ANY(:c)",
                    web=web,
                    c=unknown,
                ).all()
            )
        level = min(ranks[c] for c in pending)
        current = sorted(c for c in pending if ranks[c] == level)
        batches += 1
        claims = {
            r["claim"]: dict(r)
            for r in ctx.sql(
                """SELECT claim,status,statements,changed_seq FROM web_claims
                   WHERE org=:org AND web=:web AND claim=ANY(:c)""",
                web=web,
                c=current,
            ).mappings()
        }
        branches = {}
        for r in ctx.sql(
            """SELECT claim,branch,status,body FROM web_branches
               WHERE org=:org AND web=:web AND claim=ANY(:c)""",
            web=web,
            c=current,
        ).mappings():
            branches[r["claim"], r["branch"]] = dict(r)
        rules = {
            key: engine.Rule.model_validate(row["body"])
            for key, row in branches.items()
            if key[1] in pending[key[0]] and row["status"] != "withdrawn"
        }
        facts, parents = literals(ctx, web, rules.values())
        updates = []
        for key, rule in rules.items():
            evaluated += 1
            status = engine.branch_status(rule, facts, parents)
            if status != branches[key]["status"]:
                branches[key]["status"] = status
                updates.append({"claim": key[0], "branch": key[1], "status": status})
        if updates:
            ctx.sql(
                """UPDATE web_branches b SET status=u.status
                   FROM jsonb_to_recordset(cast(:u AS jsonb)) AS u(claim text,branch text,status text)
                   WHERE b.org=:org AND b.web=:web AND b.claim=u.claim AND b.branch=u.branch""",
                web=web,
                u=json.dumps(updates),
            )
        moved, notices = [], []
        for claim in current:
            before = claims[claim]
            after = engine.combine(
                (row["body"]["statement_sha256"], row["status"])
                for (c, _), row in branches.items()
                if c == claim
            )
            fresh = before["changed_seq"] == 0
            if not fresh and after == {k: before[k] for k in ("status", "statements")}:
                continue
            body["head"] += 1
            changed.append(claim)
            moved.append({"claim": claim, "seq": body["head"]} | after)
            notices.append(
                {
                    "seq": body["head"],
                    "claim": claim,
                    "before": None if fresh else before["status"],
                    "after": after["status"],
                    "statements": after["statements"],
                }
            )
        for claim in current:
            del pending[claim]
        if moved:
            ctx.sql(
                """UPDATE web_claims c SET status=u.status,statements=u.statements,changed_seq=u.seq
                   FROM jsonb_to_recordset(cast(:u AS jsonb))
                     AS u(claim text,status text,statements jsonb,seq bigint)
                   WHERE c.org=:org AND c.web=:web AND c.claim=u.claim""",
                web=web,
                u=json.dumps(moved),
            )
            ctx.sql(
                """INSERT INTO web_notices(org,web,seq,claim,before,after,statements,cause,at_us)
                   SELECT :org,:web,seq,claim,before,after,statements,cast(:cause AS jsonb),:at
                   FROM jsonb_to_recordset(cast(:n AS jsonb))
                     AS n(seq bigint,claim text,before text,after text,statements jsonb)""",
                web=web,
                n=json.dumps(notices),
                cause=json.dumps(cause),
                at=at,
            )
            for claim, branch in dependents(ctx, web, ["c " + m["claim"] for m in moved]):
                pending.setdefault(claim, set()).add(branch)
    return {"evaluated": evaluated, "changed": changed, "batches": batches}


def literals(ctx, web, rules):
    keys = {k for rule in rules for k in rule.parents()}
    pairs = [k[2:].split(" ", 1) for k in keys if k.startswith("f ")]
    facts = {}
    if pairs:
        for r in ctx.sql(
            """SELECT f.feed,f.fact,f.state,f.version FROM web_facts f
               JOIN jsonb_to_recordset(cast(:p AS jsonb)) AS q(feed text,fact text)
                 ON q.feed=f.feed AND q.fact=f.fact WHERE f.org=:org AND f.web=:web""",
            web=web,
            p=json.dumps([{"feed": a, "fact": b} for a, b in pairs]),
        ).mappings():
            facts[f"f {r['feed']} {r['fact']}"] = dict(r)
    names = [k[2:] for k in keys if k.startswith("c ")]
    parents = {}
    if names:
        parents = {
            r["claim"]: dict(r)
            for r in ctx.sql(
                """SELECT claim,status,statements FROM web_claims
                   WHERE org=:org AND web=:web AND claim=ANY(:c)""",
                web=web,
                c=names,
            ).mappings()
        }
    return facts, parents


def dependents(ctx, web, parents):
    if not parents:
        return []
    return ctx.sql(
        """SELECT DISTINCT claim,branch FROM web_edges
           WHERE org=:org AND web=:web AND parent=ANY(:p)""",
        web=web,
        p=parents,
    ).all()


def raise_ranks(ctx, web, claim, rank, needed, parents):
    """Keep parent rank < child rank. A cycle would have to pass through this raise."""
    if rank >= needed:
        return
    updates, frontier = {claim: needed}, {claim: needed}
    while frontier:
        following = {}
        for child, parent, current in ctx.sql(
            """SELECT DISTINCT e.claim,e.parent,c.rank FROM web_edges e JOIN web_claims c
                 ON c.org=e.org AND c.web=e.web AND c.claim=e.claim
               WHERE e.org=:org AND e.web=:web AND e.parent=ANY(:p)""",
            web=web,
            p=["c " + c for c in frontier],
        ).all():
            target = frontier[parent[2:]] + 1
            if max(current, updates.get(child, 0)) >= target:
                continue
            if child in parents or child == claim:
                raise HTTPException(422, "cycle")
            updates[child] = following[child] = max(target, following.get(child, 0))
        frontier = following
    ctx.sql(
        """UPDATE web_claims c SET rank=u.value::integer FROM jsonb_each_text(cast(:u AS jsonb)) u
           WHERE c.org=:org AND c.web=:web AND c.claim=u.key""",
        web=web,
        u=json.dumps(updates),
    )


def replayed(ctx, web, spec):
    row = ctx.sql(
        "SELECT body,receipt FROM web_revisions WHERE org=:org AND web=:web AND request=:r",
        web=web,
        r=digest([ctx.source, spec.request_id]),
    ).one_or_none()
    if row is None:
        return None
    if row.body != spec.model_dump(mode="json"):
        raise HTTPException(409, "request_id_conflict")
    ctx.replay = True
    return row.receipt


def record(ctx, web, spec, revision, at, receipt):
    ctx.sql(
        """INSERT INTO web_revisions(org,web,request,claim,branch,revision,author,at_us,body,receipt)
           VALUES(:org,:web,:r,:claim,:branch,:rev,:source,:at,cast(:body AS jsonb),cast(:receipt AS jsonb))""",
        web=web,
        r=digest([ctx.source, spec.request_id]),
        claim=spec.claim,
        branch=spec.branch,
        rev=revision,
        at=at,
        body=json.dumps(spec.model_dump(mode="json")),
        receipt=json.dumps(receipt),
    )


def branch_row(ctx, web, claim, branch):
    return (
        ctx.sql(
            """SELECT revision,author,status FROM web_branches
               WHERE org=:org AND web=:web AND claim=:claim AND branch=:branch""",
            web=web,
            claim=claim,
            branch=branch,
        )
        .mappings()
        .one_or_none()
    )


def check_author(ctx, old, spec):
    if old is None:
        raise HTTPException(404, "not_found")
    if old["author"] != ctx.source:
        raise HTTPException(403, "branch_author_only")
    if spec.previous_revision != old["revision"]:
        raise HTTPException(409, "stale_revision")


@router.post("/{web}/conclusions")
def publish(web: Digest, spec: Conclusion, ctx: Tenant) -> dict[str, Any]:
    """Publish or revise one branch. Another key's branch is never overwritten: compete instead."""
    ctx.allow("manager")
    row = header(ctx, web, "update")
    receipt = replayed(ctx, web, spec)
    if receipt:
        return receipt
    body = dict(row["body"])
    old = branch_row(ctx, web, spec.claim, spec.branch)
    if old is None:
        if spec.previous_revision is not None:
            raise HTTPException(409, "stale_revision")
        if (
            ctx.sql(
                "SELECT count(*) FROM web_branches WHERE org=:org AND web=:web AND claim=:claim",
                web=web,
                claim=spec.claim,
            ).scalar_one()
            >= MAX_BRANCHES
        ):
            raise HTTPException(409, "branch_limit")
    else:
        check_author(ctx, old, spec)
    rule = engine.Rule.model_validate(
        spec.model_dump(include={"statement_sha256", "supports", "excludes"})
    )
    keys = rule.parents()
    pairs = {tuple(k[2:].split(" ", 1)) for k in keys if k.startswith("f ")}
    if not {f for f, _ in pairs} <= set(body["spec"]["feeds"]):
        raise HTTPException(422, "unknown_feed")
    parents = {k[2:] for k in keys if k.startswith("c ")}
    if spec.claim in parents:
        raise HTTPException(422, "cycle")
    ranks = dict(
        ctx.sql(
            "SELECT claim,rank FROM web_claims WHERE org=:org AND web=:web AND claim=ANY(:c)",
            web=web,
            c=sorted(parents | {spec.claim}),
        ).all()
    )
    if not parents <= ranks.keys():
        raise HTTPException(422, "unknown_claim")
    needed = 1 + max((ranks[p] for p in parents), default=0)
    if spec.claim not in ranks:
        ctx.sql(
            """INSERT INTO web_claims(org,web,claim,status,statements,rank,weight,cost,changed_seq)
               VALUES(:org,:web,:claim,'recheck','{}',:rank,:weight,:cost,0)""",
            web=web,
            claim=spec.claim,
            rank=needed,
            weight=spec.weight,
            cost=spec.cost,
        )
    else:
        raise_ranks(ctx, web, spec.claim, ranks[spec.claim], needed, parents)
        ctx.sql(
            """UPDATE web_claims SET weight=:weight,cost=:cost
               WHERE org=:org AND web=:web AND claim=:claim""",
            web=web,
            claim=spec.claim,
            weight=spec.weight,
            cost=spec.cost,
        )
    revision = 1 if old is None else old["revision"] + 1
    ctx.sql(
        """INSERT INTO web_branches(org,web,claim,branch,revision,author,body,status)
           VALUES(:org,:web,:claim,:branch,:rev,:source,cast(:body AS jsonb),'recheck')
           ON CONFLICT(org,web,claim,branch) DO UPDATE
             SET revision=EXCLUDED.revision,body=EXCLUDED.body,status='recheck'""",
        web=web,
        claim=spec.claim,
        branch=spec.branch,
        rev=revision,
        body=rule.model_dump_json(),
    )
    if old is not None:
        ctx.sql(
            "DELETE FROM web_edges WHERE org=:org AND web=:web AND claim=:claim AND branch=:branch",
            web=web,
            claim=spec.claim,
            branch=spec.branch,
        )
    ctx.sql(
        """INSERT INTO web_edges(org,web,parent,claim,branch)
           SELECT :org,:web,p,:claim,:branch FROM unnest(cast(:p AS text[])) AS p""",
        web=web,
        claim=spec.claim,
        branch=spec.branch,
        p=sorted(keys),
    )
    now = ctx.sql("SELECT clock_timestamp()").scalar_one()
    at = (now - EPOCH) // timedelta(microseconds=1)
    dirty = {(spec.claim, spec.branch)}
    if pairs:
        # Read the premises as they are now. A sibling conclusion on the same fact sees the
        # same reading, so both are re-evaluated together if it moved.
        feeds = lock_feeds(ctx, web)
        dirty |= set(
            map(
                tuple,
                dependents(ctx, web, write_facts(ctx, web, read_facts(ctx, feeds, pairs, now))),
            )
        )
    cause = {"type": "revision", "claim": spec.claim, "branch": spec.branch, "revision": revision}
    work = propagate(ctx, web, body, dirty, cause, at)
    ctx.save(row, body)
    receipt = {
        "web": web,
        "claim": spec.claim,
        "branch": spec.branch,
        "revision": revision,
        "status": branch_row(ctx, web, spec.claim, spec.branch)["status"],
        "head": body["head"],
        "evaluated": work["evaluated"],
        "changed": len(work["changed"]),
        "can_execute": False,
    }
    record(ctx, web, spec, revision, at, receipt)
    return receipt


@router.post("/{web}/withdraw")
def withdraw(web: Digest, spec: Withdrawal, ctx: Tenant) -> dict[str, Any]:
    """Retract one's own branch. History and past notices remain."""
    ctx.allow("manager")
    row = header(ctx, web, "update")
    receipt = replayed(ctx, web, spec)
    if receipt:
        return receipt
    body = dict(row["body"])
    old = branch_row(ctx, web, spec.claim, spec.branch)
    check_author(ctx, old, spec)
    if old["status"] == "withdrawn":
        raise HTTPException(409, "already_withdrawn")
    revision = old["revision"] + 1
    ctx.sql(
        """UPDATE web_branches SET status='withdrawn',revision=:rev
           WHERE org=:org AND web=:web AND claim=:claim AND branch=:branch""",
        web=web,
        claim=spec.claim,
        branch=spec.branch,
        rev=revision,
    )
    ctx.sql(
        "DELETE FROM web_edges WHERE org=:org AND web=:web AND claim=:claim AND branch=:branch",
        web=web,
        claim=spec.claim,
        branch=spec.branch,
    )
    at = time_us(ctx)
    cause = {
        "type": "withdrawal",
        "claim": spec.claim,
        "branch": spec.branch,
        "reason": spec.reason,
    }
    work = propagate(ctx, web, body, {(spec.claim, spec.branch)}, cause, at)
    ctx.save(row, body)
    receipt = {
        "web": web,
        "claim": spec.claim,
        "branch": spec.branch,
        "revision": revision,
        "status": "withdrawn",
        "head": body["head"],
        "evaluated": work["evaluated"],
        "changed": len(work["changed"]),
        "can_execute": False,
    }
    record(ctx, web, spec, revision, at, receipt)
    return receipt


@router.post("/{web}/refresh")
def refresh(web: Digest, ctx: Tenant) -> dict[str, Any]:
    """Apply source corrections, authority changes and expirations since the last refresh."""
    ctx.allow("manager")
    row = header(ctx, web, "update")
    body = dict(row["body"])
    feeds = lock_feeds(ctx, web)
    now = ctx.sql("SELECT clock_timestamp()").scalar_one()
    at = (now - EPOCH) // timedelta(microseconds=1)
    moved = {f: r for f, r in feeds.items() if r["head"] > r["cursor"]}
    authority = [f for f, r in feeds.items() if r["publisher"] != r["current"]]
    pairs = set(
        map(
            tuple,
            ctx.sql(
                """SELECT f.feed,f.fact FROM web_facts f WHERE f.org=:org AND f.web=:web
                     AND (f.next_us<=:at OR f.feed=ANY(:authority))
                   UNION
                   SELECT f.feed,f.fact FROM jsonb_each_text(cast(:moved AS jsonb)) AS m(feed,cursor)
                     JOIN signal_latest l ON l.org=:org AND l.feed=m.feed AND l.seq>m.cursor::bigint
                     JOIN web_facts f ON f.org=l.org AND f.web=:web AND f.feed=l.feed AND f.fact=l.fact""",
                web=web,
                at=at,
                authority=authority,
                moved=json.dumps({f: r["cursor"] for f, r in moved.items()}),
            ).all(),
        )
    )
    touched = write_facts(ctx, web, read_facts(ctx, feeds, pairs, now)) if pairs else []
    settle_feeds(ctx, web, {f: feeds[f] for f in {*moved, *authority}})
    dirty = set(map(tuple, dependents(ctx, web, touched)))
    before = body["head"]
    work = propagate(ctx, web, body, dirty, {"type": "refresh", "facts": sorted(touched)[:32]}, at)
    if body["head"] != before:
        ctx.save(row, body)
    return {
        "web": web,
        "head": body["head"],
        "facts_read": len(pairs),
        "facts_changed": len(touched),
        "evaluated": work["evaluated"],
        "changed": work["changed"][:1000],
        "changed_count": len(work["changed"]),
        "evaluated_at_us": at,
        "can_execute": False,
    }


def pending_work(ctx, web, at):
    """True when a source moved, lost its authority or expired since the stored verdicts."""
    if ctx.sql(
        "SELECT 1 FROM web_facts WHERE org=:org AND web=:web AND next_us<=:at LIMIT 1",
        web=web,
        at=at,
    ).first():
        return True
    return bool(
        ctx.sql(
            """SELECT 1 FROM web_feeds w JOIN resources f
                 ON f.org=w.org AND f.kind=w.feed_kind AND f.id=w.feed
               LEFT JOIN api_keys k ON k.org=w.org AND k.id=f.body->>'publisher'
                 AND k.role='observer' AND NOT k.revoked AND 'audit'=ANY(k.modules)
               WHERE w.org=:org AND w.web=:web AND (w.publisher IS DISTINCT FROM k.id
                 OR ((f.body->>'head')::bigint>w.cursor AND EXISTS (
                   SELECT 1 FROM web_facts x JOIN signal_latest l
                     ON l.org=x.org AND l.feed=x.feed AND l.fact=x.fact AND l.seq>x.seq
                   WHERE x.org=w.org AND x.web=w.web AND x.feed=w.feed AND l.seq>w.cursor)))
               LIMIT 1""",
            web=web,
        ).first()
    )


@router.get("/{web}/conclusions")
def read(web: Digest, claim: Id, ctx: Tenant) -> dict[str, Any]:
    """Current branches of one claim. `current` is false while source changes await a refresh."""
    ctx.allow("manager")
    head = header(ctx, web, "share")["body"]["head"]
    row = (
        ctx.sql(
            """SELECT status,statements,rank,weight,cost,changed_seq FROM web_claims
               WHERE org=:org AND web=:web AND claim=:claim""",
            web=web,
            claim=claim,
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "not_found")
    branches = ctx.sql(
        """SELECT branch,revision,author,status,body FROM web_branches
           WHERE org=:org AND web=:web AND claim=:claim ORDER BY branch""",
        web=web,
        claim=claim,
    ).mappings()
    at = time_us(ctx)
    return {
        "web": web,
        "claim": claim,
        **row,
        "branches": [dict(b) for b in branches],
        "head": head,
        "current": not pending_work(ctx, web, at),
        "evaluated_at_us": at,
        "scope": "declared_dependencies_only",
        "can_execute": False,
    }


@router.get("/{web}/history")
def history(
    web: Digest,
    claim: Id,
    ctx: Tenant,
    after: Annotated[int, Query(ge=0, le=2**53 - 1)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> dict[str, Any]:
    """Every revision of a claim's branches, and its verdict changes after a sequence."""
    ctx.allow("manager")
    header(ctx, web, "share")
    revisions = ctx.sql(
        """SELECT branch,revision,author,at_us,body FROM web_revisions
           WHERE org=:org AND web=:web AND claim=:claim ORDER BY at_us,branch,revision LIMIT 1000""",
        web=web,
        claim=claim,
    ).mappings()
    return {
        "web": web,
        "claim": claim,
        "revisions": [dict(r) for r in revisions],
        **notices_page(ctx, web, after, limit, claim),
        "can_execute": False,
    }


def notices_page(ctx, web, after, limit, claim=None):
    rows = [
        dict(r)
        for r in ctx.sql(
            """SELECT seq,claim,before,after,statements,cause,at_us FROM web_notices
               WHERE org=:org AND web=:web AND seq>:after
                 AND (cast(:claim AS text) IS NULL OR claim=:claim)
               ORDER BY seq LIMIT :n""",
            web=web,
            after=after,
            claim=claim,
            n=limit + 1,
        ).mappings()
    ]
    return {
        "notices": rows[:limit],
        "next": rows[:limit][-1]["seq"] if rows else after,
        "has_more": len(rows) > limit,
    }


@router.get("/{web}/notices")
def notices(
    web: Digest,
    ctx: Tenant,
    after: Annotated[int, Query(ge=0, le=2**53 - 1)] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> dict[str, Any]:
    """Verdict changes after `after`, or after this consumer's acknowledged cursor."""
    ctx.allow("manager")
    head = header(ctx, web, "share")["body"]["head"]
    cursor = (
        ctx.sql(
            "SELECT cursor FROM web_cursors WHERE org=:org AND web=:web AND consumer=:source",
            web=web,
        ).scalar_one_or_none()
        or 0
    )
    return {
        "web": web,
        "head": head,
        "cursor": cursor,
        **notices_page(ctx, web, cursor if after is None else after, limit),
        "can_execute": False,
    }


@router.post("/{web}/ack")
def acknowledge(web: Digest, spec: NoticeAck, ctx: Tenant) -> dict[str, Any]:
    """Persist this consumer's position after it applied the corrections. Never backwards."""
    ctx.allow("manager")
    head = header(ctx, web, "share")["body"]["head"]
    if spec.cursor > head:
        raise HTTPException(422, "invalid_cursor")
    ctx.sql(
        "INSERT INTO web_cursors(org,web,consumer,cursor) VALUES(:org,:web,:source,0) ON CONFLICT DO NOTHING",
        web=web,
    )
    current = ctx.sql(
        "SELECT cursor FROM web_cursors WHERE org=:org AND web=:web AND consumer=:source FOR UPDATE",
        web=web,
    ).scalar_one()
    if spec.cursor < current:
        raise HTTPException(409, "cursor_backwards")
    if spec.cursor > current:
        ctx.sql(
            "UPDATE web_cursors SET cursor=:cursor WHERE org=:org AND web=:web AND consumer=:source",
            web=web,
            cursor=spec.cursor,
        )
    else:
        ctx.replay = True
    return {"web": web, "consumer": ctx.source, "cursor": spec.cursor, "head": head}


@router.get("/{web}/agenda")
def agenda(
    web: Digest,
    ctx: Tenant,
    budget: Annotated[int, Query(ge=0, le=10**12)],
) -> dict[str, Any]:
    """Uncertain sources and stale branches, by weight of unresolved dependents per unit cost.

    A source is a lapsed or missing fact, or a branch whose pins no longer match. Exact union
    of descendants, greedy order. Limited to the 256 first sources by name.
    """
    ctx.allow("manager")
    header(ctx, web, "share")
    rows = ctx.sql(
        """WITH RECURSIVE open AS (
             SELECT claim FROM web_claims WHERE org=:org AND web=:web
               AND status IN ('recheck','contested')
           ), sources AS (
             SELECT 'f '||f.feed||' '||f.fact AS source, 1::bigint AS cost FROM web_facts f
             WHERE f.org=:org AND f.web=:web AND f.state NOT IN ('present','absent')
             UNION ALL
             SELECT 'c '||b.claim, c.cost FROM web_branches b JOIN web_claims c
               ON (c.org,c.web,c.claim)=(b.org,b.web,b.claim)
             WHERE b.org=:org AND b.web=:web AND b.status='recheck' AND NOT EXISTS (
               SELECT 1 FROM web_edges e LEFT JOIN web_facts f ON f.org=e.org AND f.web=e.web
                   AND e.parent='f '||f.feed||' '||f.fact AND f.state NOT IN ('present','absent')
                 LEFT JOIN open o ON e.parent='c '||o.claim
               WHERE e.org=b.org AND e.web=b.web AND e.claim=b.claim AND e.branch=b.branch
                 AND (f.fact IS NOT NULL OR o.claim IS NOT NULL))
           )
           SELECT source,max(cost) AS cost FROM sources GROUP BY source ORDER BY source LIMIT 256""",
        web=web,
    ).all()
    # The graph is walked here: a recursive query repeated the shared branches for every source.
    weights = {
        "c " + r.claim: r
        for r in ctx.sql(
            "SELECT claim,weight,status FROM web_claims WHERE org=:org AND web=:web", web=web
        )
    }
    unresolved = {n for n, r in weights.items() if r.status in ("recheck", "contested")}
    edges = [
        (r.parent, "c " + r.claim)
        for r in ctx.sql(
            "SELECT DISTINCT parent,claim FROM web_edges WHERE org=:org AND web=:web", web=web
        )
        if "c " + r.claim in unresolved
    ]
    reach = engine.descendants([r.source for r in rows], edges)
    result = engine.agenda(
        {
            r.source: {
                "cost": r.cost,
                "claims": {
                    weights[n].claim: weights[n].weight for n in reach[r.source] if n in weights
                },
            }
            for r in rows
        },
        budget,
    )
    return {"web": web, "budget": budget, "method": "greedy_weight_per_cost", **result} | {
        "can_execute": False
    }
