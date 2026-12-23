"""Signed information-flow labels that survive the passage from one agent or organisation to another.

An envelope binds a payload digest to its parents and to a label: `taint` (untrusted origins) and `secrets`
(confidential categories). Both only grow: a label must contain the union of its parents' labels. Removing an element
needs a release signed by the key that owns this element, for this exact envelope content. Ed25519 signatures.

An envelope alone cannot show that its producer read something and kept silent. With `observer`, every envelope must
carry a receipt: the list of artefacts opened in the producer's session, signed by the broker that served them. An
artefact opened and not declared is refused. Still not detected: reading in one session and writing in another through
the producer's own memory, or reaching an artefact without the broker. A session must be a process with nothing kept.
"""

import hashlib
import json
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def seal(key, issuer, payload_sha256, taint, secrets, parents=(), releases=()):
    body = {
        "issuer": issuer,
        "payload": payload_sha256,
        "taint": sorted(taint),
        "secrets": sorted(secrets),
        "parents": sorted(parents),
    }
    return {
        "body": body,
        "releases": list(releases),
        "sig": key.sign(b"ais-label-v0" + canonical(body)).hex(),
    }


def release(key, owner, element, body):
    statement = {"owner": owner, "element": element, "body": digest(body)}
    return statement | {"sig": key.sign(b"ais-release-v0" + canonical(statement)).hex()}


class Broker:
    """The only way to open an artefact. Lives outside the producers and holds the observer key."""

    def __init__(self, key):
        self.key, self.store, self.reads = key, {}, {}

    def put(self, artefact, payload):
        self.store[artefact] = payload

    def open(self, session, artefact):
        payload = self.store[artefact]
        self.reads.setdefault(session, set()).add(artefact)
        return payload

    def receipt(self, session, body):
        statement = {
            "session": session,
            "body": digest(body),
            "reads": sorted(self.reads.get(session, ())),
        }
        return statement | {"sig": self.key.sign(b"ais-reads-v0" + canonical(statement)).hex()}


def _signed(keys, name, message, sig):
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(keys[name])).verify(
            bytes.fromhex(sig), message
        )
        return True
    except (KeyError, ValueError, InvalidSignature):
        return False


def verify(envelopes, keys, owners, observer=None):
    """envelopes in topological order. keys: issuer -> public key. owners: label element -> issuer allowed to
    release it. Returns {digest: body} or raises ValueError with the first reason."""
    seen = {}
    for env in envelopes:
        body = env["body"]
        if not _signed(keys, body["issuer"], b"ais-label-v0" + canonical(body), env["sig"]):
            raise ValueError("bad_signature")
        if observer:
            seal_of = env.get("observed") or {}
            statement = {k: seal_of.get(k) for k in ("session", "body", "reads")}
            signed = _signed(
                {"observer": observer},
                "observer",
                b"ais-reads-v0" + canonical(statement),
                seal_of.get("sig", ""),
            )
            if not signed or statement["body"] != digest(body):
                raise ValueError("unobserved_envelope")
            if not set(statement["reads"]) <= set(body["parents"]):
                raise ValueError("undeclared_read")
        freed = set()
        for r in env["releases"]:
            statement = {k: r[k] for k in ("owner", "element", "body")}
            if (
                owners.get(r["element"]) != r["owner"]
                or r["body"] != digest(body)
                or not _signed(keys, r["owner"], b"ais-release-v0" + canonical(statement), r["sig"])
            ):
                raise ValueError("bad_release")
            freed.add(r["element"])
        for kind in ("taint", "secrets"):
            inherited = set()
            for parent in body["parents"]:
                if parent not in seen:
                    raise ValueError("missing_parent")
                inherited |= set(seen[parent][kind])
            if not inherited - freed <= set(body[kind]):
                raise ValueError("label_downgrade")
        seen[digest(body)] = body
    return seen


def allowed(body, max_secrets=(), accept_taint=()):
    return set(body["secrets"]) <= set(max_secrets) and set(body["taint"]) <= set(accept_taint)


def run(payload):
    try:
        seen = verify(
            payload["envelopes"], payload["keys"], payload["owners"], payload.get("observer")
        )
        ok, reason = (
            allowed(seen[payload["subject"]], payload["max_secrets"], payload["accept_taint"]),
            None,
        )
    except (ValueError, KeyError) as error:
        ok, reason = False, str(error)
    return {
        "allowed": ok,
        "reason": reason,
        "assumptions": [
            "artefacts_open_only_through_the_broker_and_sessions_keep_no_memory"
            if payload.get("observer")
            else "producers_declare_every_artefact_read",
            "keys_and_owners_come_from_a_trusted_registry",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
