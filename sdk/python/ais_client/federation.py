"""Signed knowledge logs shared between AIS nodes, without a central authority.

Each issuer owns an append-only log signed with Ed25519. An entry names its position and the
hash of the previous one, so a log is one line of history: two signed entries that cannot both
belong to it prove that the issuer equivocated. Private keys stay with the issuer; a node only
stores and re-serves entries it verified itself.

The design follows known parts: hash-chained signed logs (Secure Scuttlebutt), split-view
detection by comparing heads (Certificate Transparency gossip, RFC 9162 section 11), signed
freshness and namespace delegation (The Update Framework). It is not an implementation of them.

The protocol section below is kept identical to `backend/engines/federation.py`, and a test
compares the two: an issuer can check any log offline exactly as a node does.
"""

import json
import re
from hashlib import sha256
from time import time_ns
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

from ais_client import Federation
from ais_client._keys import signing_key

# --- protocol (identical in the server) ---
Data = dict[str, Any]
CONTEXT = b"AIS-FEDERATION-V1\x00"
GENESIS = "0" * 64
MAX_INT = 2**53 - 1
HEX = re.compile(r"[0-9a-f]{64}\Z")
SIGNATURE = re.compile(r"[0-9a-f]{128}\Z")
NAME = re.compile(r"[a-zA-Z0-9._:/-]{1,128}\Z")
FIELDS = {
    "assert": {
        "type",
        "subject",
        "content_sha256",
        "schema",
        "license",
        "observed_at_us",
        "expires_at_us",
        "derived_from",
    },
    "retract": {"type", "target", "reason"},
    "heartbeat": {"type"},
    "rotate": {"type", "new_key", "proof"},
}


class InvalidEntry(ValueError):
    """The entry is malformed or not signed by the expected key."""


def canonical(value: Any) -> bytes:
    """Restricted JSON: objects, arrays, ASCII strings and safe integers have one encoding."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _integer(value, low=0):
    return type(value) is int and low <= value <= MAX_INT


def _is(pattern, value):
    return type(value) is str and pattern.match(value) is not None


def check_body(body: Any) -> None:
    kind = body.get("type") if type(body) is dict else None
    if type(kind) is not str or kind not in FIELDS or body.keys() != FIELDS[kind]:
        raise InvalidEntry("invalid_body")
    if kind == "assert":
        parents = body["derived_from"]
        valid = (
            all(_is(NAME, body[k]) for k in ("subject", "schema", "license"))
            and _is(HEX, body["content_sha256"])
            and _integer(body["observed_at_us"])
            and _integer(body["expires_at_us"])
            and body["observed_at_us"] < body["expires_at_us"]
            and type(parents) is list
            and len(parents) <= 32
            and all(_is(HEX, p) for p in parents)
            and parents == sorted(set(parents))
        )
    elif kind == "retract":
        valid = _is(HEX, body["target"]) and _is(NAME, body["reason"])
    elif kind == "rotate":
        valid = _is(HEX, body["new_key"]) and _is(SIGNATURE, body["proof"])
    else:
        valid = True
    if not valid:
        raise InvalidEntry("invalid_body")


def payload(entry: Data) -> Data:
    return {k: entry[k] for k in ("issuer", "seq", "prev", "at_us", "body")}


def entry_hash(entry: Data) -> str:
    # The signature is outside the hash: it authenticates the content, it does not name it.
    return sha256(CONTEXT + canonical(payload(entry))).hexdigest()


def verify_entry(entry: Any, key: str) -> str:
    """Check shape and signature under `key`. Returns the entry hash."""
    if type(entry) is not dict or entry.keys() != {
        "issuer",
        "seq",
        "prev",
        "at_us",
        "body",
        "signature",
    }:
        raise InvalidEntry("invalid_entry")
    if not (
        _is(HEX, entry["issuer"])
        and _integer(entry["seq"], 1)
        and _is(HEX, entry["prev"])
        and _integer(entry["at_us"])
        and _is(SIGNATURE, entry["signature"])
        and (entry["prev"] == GENESIS) == (entry["seq"] == 1)
    ):
        raise InvalidEntry("invalid_entry")
    body = entry["body"]
    check_body(body)
    message = CONTEXT + canonical(payload(entry))
    if len(message) > 16384:
        raise InvalidEntry("entry_too_large")
    try:
        signing_key(key).verify(bytes.fromhex(entry["signature"]), message)
        if body["type"] == "rotate":
            # The new key signs its own introduction, so nobody can claim another's key.
            signing_key(body["new_key"]).verify(
                bytes.fromhex(body["proof"]), rotation_message(entry["issuer"], body["new_key"])
            )
    except (InvalidSignature, ValueError) as exc:
        raise InvalidEntry("invalid_signature") from exc
    return entry_hash(entry)


def rotation_message(issuer: str, new_key: str) -> bytes:
    return CONTEXT + b"rotate\x00" + bytes.fromhex(issuer) + bytes.fromhex(new_key)


def public_hex(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes_raw().hex()


def issuer_id(root_key: str) -> str:
    return sha256(CONTEXT + b"issuer\x00" + bytes.fromhex(root_key)).hexdigest()


# --- end of protocol ---


class Issuer:
    """Local signer for one log. Persist `head` with the key: reusing a position is a fork."""

    def __init__(self, key: Ed25519PrivateKey, *, issuer: str | None = None, head=(0, GENESIS)):
        self._key = key
        self.id = issuer or issuer_id(public_hex(key))
        self.root_key = public_hex(key)
        self.head = head

    def append(self, body: Data, *, at_us: int | None = None) -> Data:
        check_body(body)
        seq, prev = self.head
        entry = {
            "issuer": self.id,
            "seq": seq + 1,
            "prev": prev,
            "at_us": time_ns() // 1000 if at_us is None else at_us,
            "body": body,
        }
        entry["signature"] = self._key.sign(CONTEXT + canonical(entry)).hex()
        self.head = (seq + 1, entry_hash(entry))
        return entry

    def claim(
        self,
        subject: str,
        content_sha256: str,
        *,
        schema: str,
        license: str,
        ttl_seconds: int,
        derived_from=(),
        at_us: int | None = None,
    ) -> Data:
        at = time_ns() // 1000 if at_us is None else at_us
        return self.append(
            {
                "type": "assert",
                "subject": subject,
                "content_sha256": content_sha256,
                "schema": schema,
                "license": license,
                "observed_at_us": at,
                "expires_at_us": at + ttl_seconds * 1_000_000,
                "derived_from": sorted(set(derived_from)),
            },
            at_us=at,
        )

    def retract(self, target: str, reason: str, **kw) -> Data:
        return self.append({"type": "retract", "target": target, "reason": reason}, **kw)

    def heartbeat(self, **kw) -> Data:
        """Renew the proof that no later retraction exists up to now."""
        return self.append({"type": "heartbeat"}, **kw)

    def rotate(self, new_key: Ed25519PrivateKey, **kw) -> Data:
        introduced = public_hex(new_key)
        entry = self.append(
            {
                "type": "rotate",
                "new_key": introduced,
                "proof": new_key.sign(rotation_message(self.id, introduced)).hex(),
            },
            **kw,
        )
        self._key = new_key
        return entry


def pull(local: Federation, remote: Federation, *, page: int = 100) -> Data:
    """One anti-entropy round: fetch what `remote` has and `local` lacks, and compare histories.

    Only issuers trusted by the local node are fetched. The remote peer is not trusted: every
    entry is verified by the local node, and a peer showing another signed history of a known
    position hands over the proof of the issuer's equivocation.
    """
    known = {h["issuer"]: h for h in local.heads()["heads"]}
    report = {"imported": 0, "compared": 0, "forks": [], "behind": [], "rejected": []}
    for other in remote.heads()["heads"]:
        mine = known.get(other["issuer"])
        if mine is None or mine["state"] != "active":
            continue
        issuer = other["issuer"]
        state = _pull_log(local, remote, mine, other, page, report)
        if state == "active" and other["state"] == "equivocated":
            # The peer holds a proof while both share one history: only the proof is missing.
            for proof in remote.entries(issuer, limit=1)["fork_evidence"]:
                state = local.append([proof])["state"]
                if state == "equivocated":
                    break
        if state == "equivocated":
            report["forks"].append(issuer)
    return report


def _pull_log(local, remote, mine, other, page, report):
    """Bring one log up to date. Returns the local state of its issuer."""
    issuer, state = other["issuer"], mine["state"]
    if other["head_seq"] <= mine["head_seq"]:
        report["behind"] += [issuer] if other["head_seq"] < mine["head_seq"] else []
        if other["head_seq"] == 0 or (
            other["head_seq"] == mine["head_seq"] and other["head_hash"] == mine["head_hash"]
        ):
            return state
        batch = remote.entries(issuer, after=other["head_seq"] - 1, limit=1)["entries"]
        report["compared"] += 1
        if not batch:
            return state
        result = local.append(batch)
        if result["rejected"]:
            return _first_difference(local, remote, issuer, other["head_seq"]) or state
        return result["state"]
    after = mine["head_seq"]
    while True:
        chunk = remote.entries(issuer, after=after, limit=page)
        if not chunk["entries"]:
            return state
        result = local.append(chunk["entries"])
        state = result["state"]
        report["imported"] += result["accepted"]
        if state == "equivocated":
            return state
        if result["rejected"]:
            proved = _first_difference(local, remote, issuer, result["head_seq"])
            if proved == "equivocated":
                return proved
        if result["head_seq"] <= after:
            report["rejected"].append({"issuer": issuer, "reason": result["rejected"]})
            return state
        after = result["head_seq"]
        if not chunk["has_more"]:
            return state


def _first_difference(local, remote, issuer, high):
    """Offer the first entry on which both logs differ. After a key rotation in one history, only
    that entry is signed by a key the local node knows, so later ones prove nothing."""
    low = 0  # both logs agree up to `low`, and are compared up to `high`
    first = None
    while low < high:
        middle = (low + high) // 2
        ours, theirs = (
            n.entries(issuer, after=middle, limit=1)["entries"] for n in (local, remote)
        )
        if not ours or not theirs:
            return None
        if ours == theirs:
            low = middle + 1
        else:
            high, first = middle, theirs
    return local.append(first)["state"] if first else None


def as_signal_fact(answer: Data, *, event_id: str, previous_version: str | None) -> Data | None:
    """Turn a resolved subject into a Signal publication, or None when nothing is known yet.

    The version is the content digest plus the entry that states it, so a conclusion can pin
    either. An answer that is no longer usable invalidates the fact instead of vanishing.
    """
    usable = answer["status"] == "agreed"
    ttl = (answer["valid_until_us"] - answer["evaluated_at_us"]) // 1_000_000 if usable else 0
    # Less than one second left cannot be expressed without extending it.
    usable = ttl > 0
    if not usable and previous_version is None:
        return None
    if usable:
        content = answer["content_sha256"]
        entry = min(s["hash"] for s in answer["statements"] if s["state"] == "usable")
        version = f"{content}.{entry[:32]}"
        if version == previous_version:
            version = f"{content}.{entry[:24]}-{answer['evaluated_at_us']}"
    else:
        version, ttl = f"unusable.{answer['evaluated_at_us']}", 1
    seconds, micros = divmod(answer["evaluated_at_us"], 1_000_000)
    from datetime import UTC, datetime

    return {
        "event_id": event_id,
        "fact": answer["subject"],
        "previous_version": previous_version,
        "version": version,
        "observed_at": datetime.fromtimestamp(seconds, UTC).replace(microsecond=micros).isoformat(),
        "ttl_seconds": ttl,
        "present": True,
        "invalidated": not usable,
    }
