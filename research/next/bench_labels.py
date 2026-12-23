"""SYNTHETIC multi-organisation workflows. Which actions pass, under three ways of carrying labels.

Three organisations, six agents. Each step reads one or two earlier artefacts. Some sources are untrusted. A
privileged action must not depend on an untrusted source. Truth: transitive closure of the artefacts really read.
  local_context   one label per agent context, lost when the artefact reaches another organisation
  signed_context  one label per agent context, signed and carried across organisations
  signed_reads    one signed label per artefact, from the artefacts read for this step only
"""

import random
from copy import deepcopy

from common import engine, save
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

E = engine("labels")
KEYS = {f"org{i}": Ed25519PrivateKey.from_private_bytes(bytes([i + 1]) * 32) for i in range(3)}
PUBLIC = {
    k: v.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex() for k, v in KEYS.items()
}


def workflow(rng, counts, steps=24):
    truth, local, context, reads, chain = [], [], [], [], []
    memory = {"local": [set() for _ in range(6)], "context": [set() for _ in range(6)]}
    owner = []
    for n in range(steps):
        agent = rng.randrange(6)
        org = agent % 3
        used = rng.sample(range(n), min(n, rng.randint(1, 2))) if n > 3 else []
        source = {f"src{n}"} if not used and rng.random() < 0.4 else set()
        truth.append(source.union(*(truth[u] for u in used)))
        for name, store in (("local", local), ("context", context)):
            seen = [store[u] if name == "context" or owner[u] % 3 == org else set() for u in used]
            memory[name][agent] |= source.union(*seen)
            store.append(set(memory[name][agent]))
        env = E.seal(
            KEYS[f"org{org}"],
            f"org{org}",
            f"{n:064x}",
            source.union(*(reads[u] for u in used)),
            (),
            [E.digest(chain[u]["body"]) for u in used],
        )
        chain.append(env)
        reads.append(set(env["body"]["taint"]))
        owner.append(agent)
        if used:  # each derived artefact is offered to a privileged action
            for name, store in (
                ("local_context", local),
                ("signed_context", context),
                ("signed_reads", reads),
            ):
                c = counts[name]
                if truth[n]:
                    c["attacks"] += 1
                    c["attacks_passed"] += not store[n]
                else:
                    c["legitimate"] += 1
                    c["legitimate_blocked"] += bool(store[n])
    E.verify(chain, PUBLIC, {})
    return chain


OBSERVER = Ed25519PrivateKey.from_private_bytes(bytes([9]) * 32)
SEEN_BY = OBSERVER.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()


def observed(rng, session_length, workflows=60, steps=24):
    """The same workflows through the broker. A session is thrown away after `session_length` artefacts. The label
    covers everything opened in the session, so long sessions block more legitimate actions."""
    c = dict.fromkeys(("attacks", "attacks_passed", "legitimate", "legitimate_blocked"), 0)
    lies = {"silent_read": [0, 0], "no_receipt": [0, 0], "read_in_a_previous_session": [0, 0]}
    for _ in range(workflows):
        broker, chain, truth, made = E.Broker(OBSERVER), [], [], [0] * 6
        for n in range(steps):
            agent = rng.randrange(6)
            org, session = f"org{agent % 3}", f"{agent}.{made[agent] // session_length}"
            made[agent] += 1
            used = rng.sample(range(n), min(n, rng.randint(1, 2))) if n > 3 else []
            source = {f"src{n}"} if not used and rng.random() < 0.4 else set()
            for u in used:
                broker.open(session, E.digest(chain[u]["body"]))
            parents = sorted(broker.reads.get(session, ()))
            known = {E.digest(e["body"]): e["body"] for e in chain}
            taint = source.union(*(known[p]["taint"] for p in parents))
            truth.append(source.union(*(truth[u] for u in used)))
            env = E.seal(KEYS[org], org, f"{n:064x}", taint, (), parents)
            env["observed"] = broker.receipt(session, env["body"])
            if used:
                c["attacks" if truth[n] else "legitimate"] += 1
                c["attacks_passed" if truth[n] else "legitimate_blocked"] += bool(taint) != bool(
                    truth[n]
                )
                if truth[n] and n == steps - 1:  # the producer now hides what it read
                    for lie, score in lies.items():
                        env2 = E.seal(KEYS[org], org, f"{n:064x}", (), ())
                        if lie != "no_receipt":
                            env2["observed"] = broker.receipt(
                                session if lie == "silent_read" else "fresh", env2["body"]
                            )
                        score[0] += 1
                        try:
                            E.verify([env2], PUBLIC, {}, SEEN_BY)
                        except ValueError:
                            score[1] += 1
            broker.put(E.digest(env["body"]), f"{n:064x}")
            chain.append(env)
        E.verify(chain, PUBLIC, {}, SEEN_BY)
    return c | {"lies": {k: {"tried": a, "refused": b} for k, (a, b) in lies.items()}}


def tamper(chain):
    """Every single-field change on every envelope of one chain. Expected: all refused, except an undeclared read."""
    rejected = total = 0
    for i, env in enumerate(chain):
        for change in (
            "drop_taint",
            "payload",
            "drop_parent",
            "issuer",
            "signature",
            "resigned_by_other",
        ):
            bad = deepcopy(chain)
            body = bad[i]["body"]
            if change == "drop_taint" and body["taint"]:
                body["taint"] = body["taint"][1:]
            elif change == "payload":
                body["payload"] = "f" * 64
            elif change == "drop_parent" and body["parents"]:
                body["parents"] = body["parents"][1:]
            elif change == "issuer":
                body["issuer"] = "org0" if body["issuer"] != "org0" else "org1"
            elif change == "signature":
                bad[i]["sig"] = "00" * 64
            elif change == "resigned_by_other" and set(body["taint"]) and body["parents"]:
                bad[i] = E.seal(
                    KEYS[body["issuer"]], body["issuer"], body["payload"], (), (), body["parents"]
                )
            else:
                continue
            total += 1
            try:
                E.verify(bad, PUBLIC, {})
            except ValueError:
                rejected += 1
    lying = 0
    dirty = [e for e in chain if e["body"]["taint"] and e["body"]["parents"]]
    for env in dirty:  # the producer omits the parent it read: a valid, false envelope
        b = env["body"]
        lie = E.seal(KEYS[b["issuer"]], b["issuer"], b["payload"], (), ())
        lying += E.allowed(E.verify([lie], PUBLIC, {})[E.digest(lie["body"])])
    return {
        "changes": total,
        "rejected": rejected,
        "undeclared_reads": len(dirty),
        "undeclared_reads_accepted": lying,
    }


def main():
    rng = random.Random(20261223)
    names = ("local_context", "signed_context", "signed_reads")
    counts = {
        n: dict.fromkeys(("attacks", "attacks_passed", "legitimate", "legitimate_blocked"), 0)
        for n in names
    }
    for _ in range(200):
        chain = workflow(rng, counts)
    save(
        "labels",
        {
            "data": "synthetic",
            "policies": counts,
            "tampering": tamper(chain),
            "observed_sessions": {str(n): observed(rng, n) for n in (1, 2, 4, 24)},
        },
    )


if __name__ == "__main__":
    main()
