"""Nodes exchanging logs over HTTP. Each node here is a tenant isolated by RLS."""

from time import time_ns
from uuid import uuid4

import pytest
from ais_client import APIError, Client
from ais_client.federation import Issuer, as_signal_fact, entry_hash, pull
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

C1, C2 = "1" * 64, "2" * 64


@pytest.fixture
def nodes(db):
    from backend.core import issue
    from demos.loopback import local_server

    with local_server() as base:
        clients = []

        def node(org=None, role="manager", modules=("knowledge", "audit")):
            org = org or uuid4().hex
            kid, key = issue(org, role, modules)
            client = Client(base, key)
            client.org, client.key_id = org, kid
            clients.append(client)
            return client

        yield node
        for c in clients:
            c._http.close()


def issuer():
    return Issuer(Ed25519PrivateKey.generate())


def trust(node, who, namespaces=("geo/",), silence=3600):
    return node.federation.trust(
        {
            "public_key": who.root_key,
            "namespaces": list(namespaces),
            "max_silence_seconds": silence,
        }
    )


def claim(who, content=C1, subject="geo/fr", **kw):
    return who.claim(subject, content, schema="v1", license="CC0-1.0", ttl_seconds=600, **kw)


def refused(fn, *args):
    with pytest.raises(APIError) as err:
        fn(*args)
    return err.value.status, err.value.code


def test_statement_correction_and_retraction_travel_through_a_relay(nodes):
    a, b, c = nodes(), nodes(), nodes()
    who = issuer()
    for n in (a, b, c):
        assert trust(n, who)["issuer"] == who.id
    first = claim(who)
    assert a.federation.append([first])["accepted"] == 1
    assert a.federation.append([first])["duplicates"] == 1
    assert pull(b.federation, a.federation)["imported"] == 1
    # c never talks to a: b relays entries it cannot alter.
    assert pull(c.federation, b.federation)["imported"] == 1
    assert c.federation.resolve("geo/fr")["content_sha256"] == C1
    a.federation.append([claim(who, C2), who.retract(entry_hash(first), "corrected")])
    pull(b.federation, a.federation)
    pull(c.federation, b.federation)
    answers = [n.federation.resolve("geo/fr") for n in (a, b, c)]
    assert {x["content_sha256"] for x in answers} == {C2}
    assert pull(c.federation, a.federation) == {
        "imported": 0,
        "compared": 0,
        "forks": [],
        "behind": [],
        "rejected": [],
    }


def test_two_faced_issuer_is_caught_when_two_nodes_compare(nodes):
    a, b = nodes(), nodes()
    key = Ed25519PrivateKey.generate()
    front, back = Issuer(key), Issuer(key)
    for n in (a, b):
        trust(n, front)
    a.federation.append([claim(front, C1)])
    b.federation.append([claim(back, C2), claim(back, C2)])
    assert a.federation.resolve("geo/fr")["status"] == "agreed"
    # Same position with another content, seen from the shorter and from the longer log.
    assert pull(a.federation, b.federation)["forks"] == [front.id]
    assert pull(b.federation, a.federation)["forks"] == [front.id]
    for n in (a, b):
        answer = n.federation.resolve("geo/fr")
        assert answer["status"] == "unresolved"
        assert {s["state"] for s in answer["statements"]} == {"issuer_equivocated"}
        assert len(n.federation.entries(front.id)["fork_evidence"]) == 1
        assert refused(n.federation.set_state, front.id, "active") == (409, "issuer_equivocated")
    assert a.federation.append([claim(front, C1)])["rejected"] == "issuer_equivocated"


def test_proof_of_a_fork_reaches_nodes_that_saw_one_history(nodes):
    a, b, c = nodes(), nodes(), nodes()
    key = Ed25519PrivateKey.generate()
    front, back = Issuer(key), Issuer(key)
    for n in (a, b, c):
        trust(n, front)
    a.federation.append([claim(front, C1), front.heartbeat()])
    c.federation.append([claim(back, C2)])
    assert pull(b.federation, a.federation)["forks"] == []
    assert pull(b.federation, c.federation)["forks"] == [front.id]
    # a and b hold the same entries. b's proof, not a comparison, convinces a.
    assert pull(a.federation, b.federation)["forks"] == [front.id]
    # A newcomer learns the log and the proof in one round.
    late = nodes()
    trust(late, front)
    assert pull(late.federation, a.federation)["forks"] == [front.id]


def test_hostile_relay_cannot_forge_reorder_or_skip(nodes):
    a = nodes()
    who, stranger = issuer(), issuer()
    trust(a, who)
    one, two, three = claim(who), claim(who, C2), who.heartbeat()
    forged = one | {"body": one["body"] | {"content_sha256": C2}}
    assert a.federation.append([forged])["rejected"] == "invalid_signature"
    assert a.federation.append([two])["rejected"] == "gap"
    partial = a.federation.append([one, three])
    assert (partial["accepted"], partial["rejected"]) == (1, "gap")
    assert refused(a.federation.append, [claim(stranger)]) == (404, "issuer_not_trusted")
    assert refused(a.federation.append, [two, claim(stranger)]) == (422, "one_issuer_per_batch")
    future = Issuer(who._key, head=who.head)
    a.federation.append([two, three])
    late = future.heartbeat(at_us=time_ns() // 1000 + 10**9)
    assert a.federation.append([late])["rejected"] == "invalid_time"


def test_withheld_retraction_is_bounded_by_silence(nodes):
    a = nodes()
    who = issuer()
    trust(a, who, silence=1)
    old = time_ns() // 1000 - 2_000_000
    a.federation.append([claim(who, at_us=old)])
    # The relay says nothing about newer entries. The node stops relying on the issuer anyway.
    assert a.federation.resolve("geo/fr")["statements"][0]["state"] == "issuer_silent"
    a.federation.append([who.heartbeat()])
    assert a.federation.resolve("geo/fr")["status"] == "agreed"


def test_isolation_roles_and_suspension(nodes):
    a, other = nodes(), nodes()
    who = issuer()
    trust(a, who)
    a.federation.append([claim(who)])
    assert other.federation.heads()["heads"] == []
    assert refused(other.federation.entries, who.id) == (404, "issuer_not_trusted")
    reader = nodes(a.org, "reader")
    assert reader.federation.resolve("geo/fr")["status"] == "agreed"
    assert refused(reader.federation.append, [who.heartbeat()])[0] == 403
    assert refused(nodes(a.org, modules=("audit",)).federation.heads)[0] == 403
    a.federation.set_state(who.id, "suspended")
    assert a.federation.resolve("geo/fr")["status"] == "unresolved"
    assert refused(a.federation.append, [who.heartbeat()]) == (409, "issuer_suspended")
    a.federation.set_state(who.id, "active")
    assert a.federation.resolve("geo/fr")["status"] == "agreed"


def test_remote_retraction_corrects_a_local_conclusion(nodes):
    """Federation, Signal and the conclusion web as one path."""
    manager = nodes()
    observer = nodes(manager.org, "observer", ("audit",))
    who = issuer()
    trust(manager, who)
    first = claim(who)
    manager.federation.append([first])
    feed = manager.signal.register_feed({"request_id": "fed", "publisher": observer.key_id})["id"]
    answer = manager.federation.resolve("geo/fr")
    fact = as_signal_fact(answer, event_id="e1", previous_version=None)
    observer.signal.publish(feed, fact)
    web = manager.web.create("w", [feed])["id"]
    manager.web.publish(
        web,
        {
            "request_id": "r",
            "claim": "route",
            "statement_sha256": C1,
            "supports": [
                [
                    {
                        "kind": "fact",
                        "feed": feed,
                        "fact": "geo/fr",
                        "version": C1,
                        "match": "content",
                    }
                ]
            ],
        },
    )
    assert manager.web.read(web, "route")["status"] == "supported"
    renewed = as_signal_fact(
        manager.federation.resolve("geo/fr"), event_id="e2", previous_version=fact["version"]
    )
    observer.signal.publish(feed, renewed)
    assert manager.web.refresh(web)["changed"] == []
    manager.federation.append([who.retract(entry_hash(first), "wrong")])
    gone = as_signal_fact(
        manager.federation.resolve("geo/fr"), event_id="e3", previous_version=renewed["version"]
    )
    assert gone["invalidated"]
    observer.signal.publish(feed, gone)
    assert manager.web.refresh(web)["changed"] == ["route"]
    assert manager.web.read(web, "route")["status"] == "recheck"
    assert (
        as_signal_fact(answer | {"status": "conflict"}, event_id="x", previous_version=None) is None
    )


def test_resolution_during_replacement_sees_one_state(nodes, monkeypatch):
    """A replacement arriving between two queries of one resolution must not hide the subject."""
    from concurrent.futures import ThreadPoolExecutor, TimeoutError

    from backend.core import Context

    a = nodes()
    who = issuer()
    trust(a, who)
    a.federation.append([claim(who)])
    following = [claim(who, C2)]
    original = Context.sql
    with ThreadPoolExecutor(1) as pool:
        writes = []

        def interleave(ctx, query, **values):
            result = original(ctx, query, **values)
            if "DISTINCT ON (issuer)" in query and not writes:
                writes.append(pool.submit(a.federation.append, following))
                try:
                    writes[0].result(timeout=0.5)
                except TimeoutError:
                    pass  # waits for this resolution, as required
            return result

        with monkeypatch.context() as patch:
            patch.setattr(Context, "sql", interleave)
            assert a.federation.resolve("geo/fr")["content_sha256"] == C1
        assert writes[0].result()["accepted"] == 1
    assert a.federation.resolve("geo/fr")["content_sha256"] == C2
