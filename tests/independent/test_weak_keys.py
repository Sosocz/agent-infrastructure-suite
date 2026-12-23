"""Ed25519 keys of small order: anyone can sign for them, so no verifier may accept them."""

import json
import subprocess
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

import pytest
from ais_client import _keys
from ais_client import federation as client
from ais_client.verify import Registry, verify
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from backend import attestations
from backend.engines import keys
from tests.independent.test_attestations_vectors import small_order_points

P = 2**255 - 19


def test_list_matches_curve_arithmetic_and_files_are_identical():
    # The torsion points are computed here from the curve equation, not copied.
    assert {y for _, y in small_order_points()} == keys.SMALL_ORDER == _keys.SMALL_ORDER
    source = Path(keys.__file__).read_text(encoding="utf-8")
    assert source == Path(_keys.__file__).read_text(encoding="utf-8")
    alone = Path(attestations.__file__).read_text(encoding="utf-8")
    assert source[source.index("FIELD =") :] in alone


def encodings():
    for y in sorted(keys.SMALL_ORDER):
        for value in (y, y + P):
            for sign in (0, 1 << 255):
                if value < 2**255:
                    yield (value | sign).to_bytes(32, "little")


def test_forgery_works_without_the_check_and_is_refused_with_it():
    forged = 0
    for raw in encodings():
        for text in range(32):
            try:
                identity = (1).to_bytes(32, "little") + bytes(32)
                Ed25519PublicKey.from_public_bytes(raw).verify(identity, b"%d" % text)
                forged += 1
            except (InvalidSignature, ValueError):
                pass
        for module in (keys, _keys):
            with pytest.raises(ValueError, match="weak_public_key"):
                module.signing_key(raw)
    assert forged > 32  # the danger is real with the library alone
    good = Ed25519PrivateKey.generate()
    message = good.sign(b"m")
    keys.signing_key(good.public_key().public_bytes_raw().hex()).verify(message, b"m")


def test_federation_certificates_and_typescript_refuse_a_weak_key():
    weak = (1).to_bytes(32, "little")
    signature = (weak + bytes(32)).hex()
    entry = {
        "issuer": sha256(weak).hexdigest(),
        "seq": 1,
        "prev": client.GENESIS,
        "at_us": 1,
        "body": {"type": "heartbeat"},
        "signature": signature,
    }
    with pytest.raises(client.InvalidEntry):
        client.verify_entry(entry, weak.hex())
    kid = sha256(weak).hexdigest()
    document = {
        "payloadType": "application/vnd.ais.mission-certificate.v1+json",
        "payload": b64encode(b"{}").decode(),
        "signatures": [{"keyid": kid, "sig": b64encode(weak + bytes(32)).decode()}],
    }
    trust = {"keys": [{"organization": "o", "public_key": weak.hex(), "state": "active"}]}
    with pytest.raises(ValueError, match="weak_public_key"):
        verify(document, Registry.model_validate(trust), organization="o", job_id="j", scope=None)
    script = """
import {readFileSync} from "node:fs";
import {verifyCertificateOffline} from "./sdk/typescript/src/verify.ts";
const [doc,trust]=JSON.parse(readFileSync(0,"utf8"));
let verifies=0; const old=crypto.subtle.verify.bind(crypto.subtle);
crypto.subtle.verify=(...a)=>{verifies++; return old(...a)};
let refused=false;
try {await verifyCertificateOffline(doc,trust,{organization:"o",job_id:"j",scope:null});}
catch {refused=true}
console.log(refused,verifies);
"""
    done = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        input=json.dumps([document, trust]),
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.split() == ["true", "0"]  # refused before any signature check
