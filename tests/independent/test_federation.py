"""Protocol checks without a server: tampering, forks, derivation and origin counting."""

import copy
from pathlib import Path

import pytest
from ais_client import federation as sdk
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.engines import federation as engine

C1, C2 = "1" * 64, "2" * 64
T = 1_800_000_000_000_000
S = 1_000_000


def signer(byte):
    return sdk.Issuer(Ed25519PrivateKey.from_private_bytes(bytes([byte]) * 32))


def claim(issuer, subject="geo/fr", content=C1, at=T, ttl=1000, parents=()):
    return issuer.claim(
        subject,
        content,
        schema="v1",
        license="CC0-1.0",
        ttl_seconds=ttl,
        derived_from=parents,
        at_us=at,
    )


class Node:
    """Minimal local store feeding the pure resolver."""

    def __init__(self, *issuers, silence=10_000, namespaces=("geo/",)):
        self.entries, self.log = {}, []
        self.issuers = {
            i.id: {
                "state": "active",
                "namespaces": list(namespaces),
                "max_silence_us": silence * S,
                "head_at_us": None,
            }
            for i in issuers
        }

    def add(self, *entries):
        for e in entries:
            self.entries[engine.entry_hash(e)] = e
            self.issuers[e["issuer"]]["head_at_us"] = e["at_us"]
        return [engine.entry_hash(e) for e in entries]

    def resolve(self, subject="geo/fr", now=T + S):
        latest, retracted = {}, set()
        for h, e in sorted(self.entries.items(), key=lambda kv: kv[1]["seq"]):
            if e["body"]["type"] == "assert":
                latest[e["issuer"], e["body"]["subject"]] = h
            if e["body"]["type"] == "retract":
                target = self.entries.get(e["body"]["target"])
                if target and target["issuer"] == e["issuer"]:
                    retracted.add(e["body"]["target"])
        return engine.judge(subject, self.entries, self.issuers, retracted, latest, now)


def states(answer):
    return sorted(s["state"] for s in answer["statements"])


def test_protocol_source_is_identical_in_client_and_server():
    def section(path):
        text = Path(path).read_text(encoding="utf-8")
        return text[text.index("# --- protocol") : text.index("# --- end of protocol")]

    assert section(sdk.__file__) == section(engine.__file__)


def test_every_altered_field_breaks_the_signature_or_the_shape():
    a = signer(1)
    entry = claim(a)
    assert engine.verify_entry(entry, a.root_key) == a.head[1]
    changes = [
        ("seq", 2),
        ("prev", "3" * 64),
        ("at_us", T + 1),
        ("issuer", "4" * 64),
        ("signature", "0" * 128),
    ]
    altered = [entry | {k: v} for k, v in changes]
    for field, value in [
        ("content_sha256", C2),
        ("subject", "geo/de"),
        ("expires_at_us", 2**53 - 1),
    ]:
        changed = copy.deepcopy(entry)
        changed["body"][field] = value
        altered.append(changed)
    altered += [entry | {"extra": 1}, {k: v for k, v in entry.items() if k != "prev"}, [], None]
    altered += [entry | {"seq": True}, entry | {"at_us": float(T)}, entry | {"at_us": 2**53}]
    altered += [entry | {"body": {"type": ["assert"]}}, entry | {"body": {"type": "unknown"}}]
    for bad in altered:
        with pytest.raises(engine.InvalidEntry):
            engine.verify_entry(bad, a.root_key)
    with pytest.raises(engine.InvalidEntry):
        engine.verify_entry(entry, signer(2).root_key)


def test_rotation_needs_both_keys_and_moves_authority():
    a, new = signer(1), Ed25519PrivateKey.from_private_bytes(b"\x09" * 32)
    old = Ed25519PrivateKey.from_private_bytes(b"\x01" * 32)
    first, turn = claim(a), a.rotate(new, at_us=T + 1)
    after = claim(a, at=T + 2)
    rotations = [(2, sdk.public_hex(new))]
    assert [engine.key_at(a.root_key, rotations, n) for n in (1, 2, 3)] == [
        a.root_key,
        a.root_key,
        rotations[0][1],
    ]
    for entry in (first, turn, after):
        engine.verify_entry(entry, engine.key_at(a.root_key, rotations, entry["seq"]))
    stolen = sdk.Issuer(old, issuer=a.id, head=(2, engine.entry_hash(turn)))
    with pytest.raises(engine.InvalidEntry):
        engine.verify_entry(claim(stolen, at=T + 3), rotations[0][1])
    # Claiming someone else's public key without its private half is refused.
    b = signer(2)
    entry = b.append(
        {"type": "rotate", "new_key": a.root_key, "proof": turn["body"]["proof"]}, at_us=T
    )
    with pytest.raises(engine.InvalidEntry):
        engine.verify_entry(entry, b.root_key)


def test_agreement_counts_origins_not_voices():
    a, b, c = signer(1), signer(2), signer(3)
    node = Node(a, b, c)
    root = node.add(claim(a))[0]
    node.add(claim(b, parents=[root]), claim(c, parents=[root]))
    answer = node.resolve()
    assert (answer["status"], answer["independent_origins"]) == ("agreed", 1)
    node.add(claim(b, at=T + 1))
    assert node.resolve()["independent_origins"] == 2
    # Removing the shared source silences every quotation of it, at any depth.
    node.add(a.retract(root, "wrong", at_us=T + 2))
    answer = node.resolve()
    assert states(answer) == ["retracted", "source_unusable", "superseded", "usable"]
    assert answer["independent_origins"] == 1


def test_conflict_scope_expiry_silence_and_unknown_sources():
    a, b = signer(1), signer(2)
    node = Node(a, b, silence=500)
    node.add(claim(a), claim(b, content=C2, ttl=100))
    assert node.resolve()["status"] == "conflict" and node.resolve()["content_sha256"] is None
    later = node.resolve(now=T + 100 * S)
    assert (later["status"], later["content_sha256"]) == ("agreed", C1)
    assert later["valid_until_us"] == T + 500 * S
    assert states(node.resolve(now=T + 500 * S)) == ["expired", "issuer_silent"]
    node.add(a.heartbeat(at_us=T + 400 * S))
    assert node.resolve(now=T + 500 * S)["status"] == "agreed"
    assert node.resolve(now=T - 1)["status"] == "unresolved"
    lonely = Node(b)
    lonely.add(claim(b, at=T, parents=["9" * 64]))
    assert states(lonely.resolve()) == ["source_unknown"]
    outside = Node(a, namespaces=("med/",))
    outside.add(claim(a))
    assert states(outside.resolve()) == ["outside_namespace"]
    node.issuers[a.id]["state"] = "equivocated"
    assert "issuer_equivocated" in states(node.resolve(now=T + 450 * S))


def test_an_issuer_cannot_retract_another_and_renewal_keeps_derivations():
    a, b = signer(1), signer(2)
    node = Node(a, b)
    root = node.add(claim(a, "geo/base"))[0]
    node.add(claim(b, parents=[root]), b.retract(root, "hostile", at_us=T))
    assert node.resolve()["status"] == "agreed"
    node.add(claim(a, "geo/base", at=T + 1))
    assert node.resolve()["status"] == "agreed"
    node.add(claim(a, "geo/base", content=C2, at=T + 2))
    assert states(node.resolve()) == ["source_unusable"]


def test_long_derivation_chain_is_iterative():
    a = signer(1)
    node, parent = Node(a), []
    for i in range(1500):
        parent = node.add(claim(a, f"geo/{i}", parents=parent))
    node.add(claim(a, parents=parent))
    assert node.resolve()["independent_origins"] == 1
