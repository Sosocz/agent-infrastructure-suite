"""Verification of signed knowledge logs, and resolution of a subject among trusted issuers.

A node trusts each issuer for named subject prefixes only, and trusts no relay: entries are
verified on arrival. A statement is usable while its issuer is active, was heard recently, did
not retract or replace it, and while every statement it derives from is usable too. Agreement
is counted by origin: ten issuers quoting one source are one origin.
"""

import json
import re
from hashlib import sha256
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

from backend.engines.keys import signing_key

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


def key_at(root_key, rotations, seq):
    """Key that must sign position `seq`. rotations: [(seq, new_key)] in log order."""
    key = root_key
    for at, new_key in rotations:
        if at < seq:
            key = new_key
    return key


def covered(namespaces, subject):
    return any(subject.startswith(n) for n in namespaces)


def judge(subject, entries, issuers, retracted, latest, now_us):
    """Resolve `subject` from verified entries only.

    entries: {hash: entry}, the statements on the subject and every known ancestor.
    issuers: {issuer: {state, namespaces, max_silence_us, head_at_us}}. retracted: hashes
    retracted by their own issuer. latest: {(issuer, subject): hash of its newest statement}.
    """
    states, horizon, origins = {}, {}, {}

    def own_state(key, entry, body):
        issuer = issuers[entry["issuer"]]
        if issuer["state"] != "active":
            return "issuer_" + issuer["state"]
        if not covered(issuer["namespaces"], body["subject"]):
            return "outside_namespace"
        if key in retracted:
            return "retracted"
        newest = latest[entry["issuer"], body["subject"]]
        if newest != key:
            replaced = entries.get(newest)
            # A renewal of the same content keeps what was derived from it.
            if body["subject"] == subject or replaced is None or newest in retracted:
                return "superseded"
            if replaced["body"]["content_sha256"] != body["content_sha256"]:
                return "superseded"
        if body["observed_at_us"] > now_us:
            return "future"
        if body["expires_at_us"] <= now_us:
            return "expired"
        if issuer["head_at_us"] + issuer["max_silence_us"] <= now_us:
            return "issuer_silent"
        return "usable"

    # Hashes make derivation acyclic: an entry can only name entries that existed before it.
    pending = [k for k, e in entries.items() if e["body"]["type"] == "assert"]
    while pending:
        key = pending[-1]
        if key in states:
            pending.pop()
            continue
        entry = entries[key]
        body = entry["body"]
        known = [p for p in body["derived_from"] if p in entries]
        missing = [p for p in known if p not in states]
        if missing:
            pending += missing
            continue
        pending.pop()
        state = own_state(key, entry, body)
        issuer = issuers[entry["issuer"]]
        limit = min(body["expires_at_us"], issuer["head_at_us"] + issuer["max_silence_us"])
        if state == "usable" and len(known) != len(body["derived_from"]):
            state = "source_unknown"
        if state == "usable" and any(states[p] != "usable" for p in known):
            state = "source_unusable"
        states[key] = state
        horizon[key] = min([limit, *(horizon[p] for p in known)])
        origins[key] = (
            frozenset().union(*(origins[p] for p in known))
            if body["derived_from"]
            else frozenset([entry["issuer"]])
        )
    statements = [
        {
            "hash": key,
            "issuer": entry["issuer"],
            "seq": entry["seq"],
            "content_sha256": entry["body"]["content_sha256"],
            "schema": entry["body"]["schema"],
            "license": entry["body"]["license"],
            "state": states[key],
            "origins": sorted(origins[key]),
        }
        for key, entry in entries.items()
        if entry["body"]["type"] == "assert" and entry["body"]["subject"] == subject
    ]
    statements.sort(key=lambda s: (s["state"] != "usable", s["content_sha256"], s["hash"]))
    usable = [s for s in statements if s["state"] == "usable"]
    contents = {s["content_sha256"] for s in usable}
    agreed = len(contents) == 1
    # A known statement that starts later can change the answer: agreement is not promised beyond.
    upcoming = [
        e["body"]["observed_at_us"]
        for e in entries.values()
        if e["body"]["type"] == "assert" and e["body"]["observed_at_us"] > now_us
    ]
    return {
        "subject": subject,
        "status": "agreed" if agreed else "conflict" if contents else "unresolved",
        "content_sha256": usable[0]["content_sha256"] if agreed else None,
        "independent_origins": len({o for s in usable for o in s["origins"]}) if agreed else 0,
        "valid_until_us": min([max(horizon[s["hash"]] for s in usable), *upcoming])
        if agreed
        else None,
        "statements": statements,
        "evaluated_at_us": now_us,
        "assumptions": [
            "issuers_are_trusted_for_their_declared_namespaces",
            "distinct_issuers_are_distinct_origins_only_if_the_operator_checked_it",
            "derivations_are_declared_an_undeclared_copy_is_not_detected",
            "a_retraction_unknown_to_every_reachable_node_is_bounded_by_max_silence",
        ],
        "can_execute": False,
    }
