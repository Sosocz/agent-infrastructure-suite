"""Durable web: incremental refresh against full recomputation, corrections, concurrency."""

import random
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from backend.engines import conclusions as engine
from tests.independent.test_conclusion_web import A, B, random_rule

OPTS = {"modules": ("audit",)}


class Source:
    """One Signal feed with its observer key."""

    def __init__(self, api, tenant=None):
        from backend.core import issue

        self.api, self.tenant = api, tenant or api.org
        self.observer, self.key = issue(self.tenant, "observer", ("audit",))
        self.feed = api(
            "POST",
            "audit/signal/feeds",
            {"request_id": uuid4().hex, "publisher": self.observer},
            tenant=self.tenant,
            **OPTS,
        )["id"]
        self.versions = {}

    def say(self, fact, version, present=True, *, ttl=3600, age=0, **extra):
        body = {
            "event_id": uuid4().hex,
            "fact": fact,
            "previous_version": self.versions.get(fact),
            "version": version,
            "observed_at": (datetime.now(UTC) - timedelta(seconds=age)).isoformat(),
            "ttl_seconds": ttl,
            "present": present,
            "coverage_complete": not present,
        } | extra
        from fastapi.testclient import TestClient

        from backend.main import app

        response = TestClient(app).post(
            f"/v1/audit/signal/{self.feed}/observe", json=body, headers={"X-API-Key": self.key}
        )
        assert response.status_code == 200, response.text
        self.versions[fact] = version


@pytest.fixture
def web(api):
    source = Source(api)
    ident = api("POST", "audit/web", {"request_id": uuid4().hex, "feeds": [source.feed]}, **OPTS)[
        "id"
    ]
    return api, source, ident


def premise(source, fact, match="exact"):
    pin = {} if match == "any" else {"version": source.versions[fact]}
    return {"kind": "fact", "feed": source.feed, "fact": fact, "match": match} | pin


def put(api, ident, claim, supports, statement=A, **kw):
    code = kw.pop("code", 200)
    body = {
        "request_id": kw.pop("request_id", uuid4().hex),
        "claim": claim,
        "statement_sha256": statement,
        "supports": supports,
    } | kw
    return api("POST", f"audit/web/{ident}/conclusions", body, code=code, **OPTS)


def get(api, ident, claim):
    return api("GET", f"audit/web/{ident}/conclusions?claim={claim}", **OPTS)


def claim(name, statement=None):
    return {"kind": "claim", "claim": name} | ({"statement_sha256": statement} if statement else {})


def test_correction_reaches_dependents_and_stops_at_unchanged_values(web):
    api, source, ident = web
    for name in ("price", "stock", "backup"):
        source.say(name, "v1")
    put(api, ident, "available", [[premise(source, "stock")], [premise(source, "backup")]])
    put(api, ident, "affordable", [[premise(source, "price")]])
    put(api, ident, "order", [[claim("available"), claim("affordable")]])
    put(api, ident, "notify", [[claim("order")]])
    assert get(api, ident, "notify")["status"] == "supported"
    assert get(api, ident, "notify")["current"]

    # Another support still holds: one evaluation, nothing propagates.
    source.say("stock", "v2", present=False)
    assert not get(api, ident, "order")["current"]
    result = api("POST", f"audit/web/{ident}/refresh", **OPTS)
    assert (result["facts_changed"], result["evaluated"], result["changed"]) == (1, 1, [])

    # The pinned price moved: everything downstream becomes unresolved, not refuted.
    source.say("price", "v2")
    result = api("POST", f"audit/web/{ident}/refresh", **OPTS)
    assert result["changed"] == ["affordable", "order", "notify"]
    assert {get(api, ident, c)["status"] for c in result["changed"]} == {"recheck"}

    # The author re-reads the source and revises. The correction heals every dependent.
    fixed = put(
        api, ident, "affordable", [[premise(source, "price")]], statement=B, previous_revision=1
    )
    assert (fixed["revision"], fixed["status"], fixed["changed"]) == (2, "supported", 3)
    history = api("GET", f"audit/web/{ident}/history?claim=affordable", **OPTS)
    assert [r["revision"] for r in history["revisions"]] == [1, 2]
    assert [(n["before"], n["after"]) for n in history["notices"]] == [
        (None, "supported"),
        ("supported", "recheck"),
        ("recheck", "supported"),
    ]
    assert api("POST", f"audit/web/{ident}/refresh", **OPTS)["evaluated"] == 0


def test_expiry_and_revoked_authority_without_any_new_event(web, db):
    api, source, ident = web
    source.say("short", "v1", ttl=2)
    source.say("long", "v1")
    put(api, ident, "brief", [[premise(source, "short")]])
    put(api, ident, "stable", [[premise(source, "long")]])
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:o,true)"), {"o": api.org})
        conn.execute(text("SELECT pg_sleep(2.1)"))
    assert get(api, ident, "brief")["current"] is False
    assert api("POST", f"audit/web/{ident}/refresh", **OPTS)["changed"] == ["brief"]
    from backend.core import revoke

    revoke(source.observer)
    assert get(api, ident, "stable")["current"] is False
    assert api("POST", f"audit/web/{ident}/refresh", **OPTS)["changed"] == ["stable"]
    assert get(api, ident, "stable")["current"] is True


def test_competing_authors_contest_and_cannot_overwrite_each_other(web):
    from fastapi.testclient import TestClient

    from backend.core import issue
    from backend.main import app

    api, source, ident = web
    source.say("x", "v1")
    support = [[premise(source, "x")]]
    put(api, ident, "root", support)
    put(api, ident, "uses", [[claim("root")]])
    put(api, ident, "pinned", [[claim("root", A)]])
    rival = {"X-API-Key": issue(api.org, "manager", ("audit",))[1]}
    body = {
        "request_id": "rival",
        "claim": "root",
        "branch": "main",
        "previous_revision": 1,
        "statement_sha256": B,
        "supports": support,
    }
    client, path = TestClient(app), f"/v1/audit/web/{ident}/conclusions"
    assert client.post(path, json=body, headers=rival).json()["detail"] == "branch_author_only"
    del body["previous_revision"]
    done = client.post(path, json=body | {"branch": "rival"}, headers=rival)
    assert done.json()["status"] == "supported" and done.json()["changed"] == 3
    assert get(api, ident, "root")["status"] == "contested"
    assert get(api, ident, "uses")["status"] == get(api, ident, "pinned")["status"] == "recheck"
    withdrawal = {
        "request_id": "drop",
        "claim": "root",
        "previous_revision": 1,
        "reason": "superseded",
    }
    dropped = api("POST", f"audit/web/{ident}/withdraw", withdrawal, **OPTS)
    assert api("POST", f"audit/web/{ident}/withdraw", withdrawal, **OPTS) == dropped
    # The surviving statement supports the generic dependent, never the one pinned to A.
    assert get(api, ident, "uses")["status"] == "supported"
    assert get(api, ident, "pinned")["status"] == "recheck"


def test_requests_replay_cycles_and_scope_are_refused(web):
    api, source, ident = web
    source.say("x", "v1")
    base = [[premise(source, "x")]]
    first = put(api, ident, "a", base, request_id="one")
    assert put(api, ident, "a", base, request_id="one") == first
    put(api, ident, "a", base, statement=B, request_id="one", code=409)
    put(api, ident, "a", base, code=409)  # an existing branch needs its previous revision
    put(api, ident, "a", base, previous_revision=7, code=409)
    put(api, ident, "b", [[claim("a")]])
    put(api, ident, "c", [[claim("b")]])
    put(api, ident, "a", [[claim("c")]], previous_revision=1, code=422)
    put(api, ident, "a", [[claim("a")]], previous_revision=1, code=422)
    put(api, ident, "d", [[claim("missing")]], code=422)
    foreign = premise(source, "x") | {"feed": "0" * 64}
    put(api, ident, "d", [[foreign]], code=422)
    assert get(api, ident, "c")["rank"] == 3
    path = f"audit/web/{ident}/conclusions?claim=a"
    api("GET", path, tenant=uuid4().hex, code=404, **OPTS)
    api("GET", path, role="reader", code=403, **OPTS)
    api("GET", path, modules=("coverage",), code=403)
    other = Source(api, tenant=uuid4().hex)
    api("POST", "audit/web", {"request_id": "z", "feeds": [other.feed]}, code=404, **OPTS)


def test_consumer_resumes_corrections_from_its_own_cursor(web):
    api, source, ident = web
    source.say("x", "v1")
    put(api, ident, "a", [[premise(source, "x")]])
    put(api, ident, "b", [[claim("a")]])
    page = api("GET", f"audit/web/{ident}/notices?limit=1", **OPTS)
    assert page["has_more"] and page["next"] == 1
    assert api("POST", f"audit/web/{ident}/ack", {"cursor": 1}, **OPTS)["cursor"] == 1
    source.say("x", "v2")
    api("POST", f"audit/web/{ident}/refresh", **OPTS)
    missed = api("GET", f"audit/web/{ident}/notices", **OPTS)
    assert [n["claim"] for n in missed["notices"]] == ["b", "a", "b"]
    assert missed["notices"][-1]["cause"]["type"] == "refresh"
    api("POST", f"audit/web/{ident}/ack", {"cursor": 0}, code=409, **OPTS)
    api("POST", f"audit/web/{ident}/ack", {"cursor": 99}, code=422, **OPTS)


def test_agenda_orders_uncertain_sources_by_unresolved_weight(web):
    api, source, ident = web
    for name in ("big", "small"):
        source.say(name, "v1")
    put(api, ident, "big-1", [[premise(source, "big", "any")]], weight=5)
    put(api, ident, "big-2", [[claim("big-1")]], weight=100)
    put(api, ident, "small-1", [[premise(source, "small", "any")]], weight=7)
    for name in ("big", "small"):
        source.say(name, "v2", invalidated=True)
    api("POST", f"audit/web/{ident}/refresh", **OPTS)
    plan = api("GET", f"audit/web/{ident}/agenda?budget=1", **OPTS)
    assert plan["order"][0]["source"].endswith(" big") and plan["order"][0]["new_weight"] == 105
    assert len(plan["deferred"]) == 1 and plan["can_execute"] is False


def stored(db, org, ident):
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:o,true)"), {"o": org})
        args = {"o": org, "w": ident}
        facts = {
            f"f {r.feed} {r.fact}": {"state": r.state, "version": r.version}
            for r in conn.execute(
                text("SELECT feed,fact,state,version FROM web_facts WHERE org=:o AND web=:w"), args
            )
        }
        rows = conn.execute(
            text("SELECT claim,branch,status,body FROM web_branches WHERE org=:o AND web=:w"), args
        ).all()
        claims = {
            r.claim: {"status": r.status, "statements": r.statements}
            for r in conn.execute(
                text("SELECT claim,status,statements FROM web_claims WHERE org=:o AND web=:w"), args
            )
        }
    branches = {
        (r.claim, r.branch): None if r.status == "withdrawn" else engine.Rule.model_validate(r.body)
        for r in rows
    }
    return facts, branches, {(r.claim, r.branch): r.status for r in rows}, claims


def test_random_histories_equal_full_recomputation(web, db):
    api, source, ident = web
    rng = random.Random(77)
    names, versions = list("uvwxyz"), ("aa.1", "aa.2", "bb.1")
    for n in names:
        source.say(n, rng.choice(versions))
    revision, evaluated, full = {}, 0, 0
    for step in range(70):
        existing = sorted({c for c, _ in revision})
        if step < 25 or rng.random() < 0.35:
            index = rng.randrange(20)
            name, branch = f"c{index:02}", rng.choice(("b0", "b1"))
            earlier = [c for c in existing if c < name]
            rule = random_rule(rng, names, earlier, rng.choice((A, B))).model_dump(mode="json")
            for p in [p for g in rule["supports"] for p in g] + rule["excludes"]:
                if p["kind"] == "fact":
                    p["feed"] = source.feed
            old = revision.get((name, branch))
            body = {"request_id": uuid4().hex, "claim": name, "branch": branch} | rule
            if old:
                body["previous_revision"] = old
            receipt = api("POST", f"audit/web/{ident}/conclusions", body, **OPTS)
            revision[name, branch] = receipt["revision"]
        else:
            for n in rng.sample(names, rng.randint(1, 2)):
                version = rng.choice([v for v in versions if v != source.versions[n]])
                source.say(n, version, rng.random() < 0.6, invalidated=rng.random() < 0.1)
            evaluated += api("POST", f"audit/web/{ident}/refresh", **OPTS)["evaluated"]
            full += len(revision)
        if step % 5 == 4 or step > 60:
            api("POST", f"audit/web/{ident}/refresh", **OPTS)
            facts, branches, statuses, claims = stored(db, api.org, ident)
            assert engine.recompute(facts, branches) == (statuses, claims)
    assert 0 < evaluated < full


def test_concurrent_publishers_and_refreshes_stay_consistent(web, db):
    api, source, ident = web
    for n in "uvwx":
        source.say(n, "aa.1")
    put(api, ident, "root", [[premise(source, "u", "any")]])
    api("GET", f"audit/web/{ident}/notices", **OPTS)  # issue the key before the threads

    def work(i):
        if i % 3 == 2:
            return api("POST", f"audit/web/{ident}/refresh", **OPTS)["head"]
        return put(
            api,
            ident,
            f"n{i}",
            [[claim("root"), premise(source, "uvwx"[i % 4], "any")]],
        )["head"]

    def speak(i):
        source.say("u", f"aa.{i + 2}", present=i % 2 == 0)

    with ThreadPoolExecutor(8) as pool:
        results = [pool.submit(work, i) for i in range(24)]
        talk = pool.submit(lambda: [speak(i) for i in range(6)])
        [r.result() for r in results]
        talk.result()
    api("POST", f"audit/web/{ident}/refresh", **OPTS)
    facts, branches, statuses, claims = stored(db, api.org, ident)
    assert engine.recompute(facts, branches) == (statuses, claims)
    seqs, after = [], 0
    while True:
        page = api("GET", f"audit/web/{ident}/notices?after={after}", **OPTS)
        seqs += [n["seq"] for n in page["notices"]]
        after = page["next"]
        if not page["has_more"]:
            break
    assert seqs == list(range(1, page["head"] + 1))


def test_one_read_never_mixes_two_states(web, monkeypatch):
    """Counter-example by codex1: a refresh committing inside a read made a stale verdict current."""
    from concurrent.futures import ThreadPoolExecutor, TimeoutError

    from backend.modules import conclusion_web as module

    api, source, ident = web
    source.say("stock", "v1")
    put(api, ident, "available", [[premise(source, "stock", "any")]])
    source.say("stock", "v2", present=False)
    original = module.pending_work
    with ThreadPoolExecutor(1) as pool:

        def interleave(*args):
            refresh = pool.submit(api, "POST", f"audit/web/{ident}/refresh", **OPTS)
            try:
                refresh.result(timeout=0.5)
            except TimeoutError:
                pass  # serialized behind this read, as required
            return original(*args)

        with monkeypatch.context() as patch:
            patch.setattr(module, "pending_work", interleave)
            answer = get(api, ident, "available")
    assert (answer["status"], answer["current"]) != ("supported", True)
    assert (after := get(api, ident, "available"))["status"] == "contradicted" and after["current"]


def test_validity_beyond_the_calendar(web):
    api, source, ident = web
    source.say("old", "v1", ttl=20_000_000_000, observed_at="1600-01-01T00:00:00Z")
    source.say("long", "v1", ttl=10**12)
    put(api, ident, "dated", [[premise(source, "old"), premise(source, "long")]])
    assert get(api, ident, "dated")["current"]
