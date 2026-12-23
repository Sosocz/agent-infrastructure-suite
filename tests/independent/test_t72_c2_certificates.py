"""T72-C2. Independent DSSE bytes, exact joint states and real Ed25519 signatures."""

import json
import os
import subprocess
from base64 import b64decode, b64encode
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from itertools import product
from math import ceil
from pathlib import Path

import pytest
from ais_client.verify import verify_certificate_offline
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend import attestations as dsse
from tests.independent.test_t72_c2_sampling import CASES, joint, reference

ORG = "offline"
JOB = "audit"
SCOPE = {
    "revision": "batch1",
    "data_version": "c" * 64,
    "rule_version": "a" * 64,
    "observer": "b" * 32,
    "separation": "operator_issued",
}


def fixture_keys(org=ORG):
    # Reproducible public test vector, never an operator key.
    signer = Ed25519PrivateKey.from_private_bytes(sha256(b"AIS T72 public test fixture").digest())
    raw = signer.public_key().public_bytes_raw()
    registry = dsse.Registry(
        keys=[{"organization": org, "public_key": raw.hex(), "state": "active"}]
    )
    return signer, registry, sha256(raw).hexdigest()


def wire(claims, signer):
    version = claims["schema_version"].split("/")[-1]
    media = f"application/vnd.ais.mission-certificate.v{version}+json".encode()
    payload = json.dumps(claims, ensure_ascii=False, separators=(",", ":")).encode()
    pae = b" ".join(
        (b"DSSEv1", str(len(media)).encode(), media, str(len(payload)).encode(), payload)
    )
    return {
        "payloadType": media.decode(),
        "payload": b64encode(payload).decode(),
        "signatures": [{"keyid": claims["key_id"], "sig": b64encode(signer.sign(pae)).decode()}],
    }


def vector(version, kid, guarantee=None, minimum="0.8"):
    if version in (2, 4):
        guarantee = {
            "kind": "statistical",
            "method": "ppr_confidence_sequence",
            "risk_limit": "0.05",
            "prior_a": "1",
            "prior_b": "1",
            "population": "6",
            "tolerance": "1",
            "checked": "6",
            "defects": "0",
            "state": "proved",
            "seed_digest": "a" * 64,
        }
    valid = guarantee is None or guarantee["state"] in {"proved", "certified"}
    checks = {"closed": True, "contract": valid, "replay": True, "not_revoked": True}
    checks["sample_audit" if guarantee else "coverage"] = valid
    n = 6 if guarantee is None else int(guarantee["population"])
    checked = n if guarantee is None else int(guarantee["checked"])
    bad = 0 if guarantee is None else int(guarantee["defects"])
    # The insertion order here is the historical wire contract, independent of Pydantic.
    return {
        "schema_version": f"ais.mission-certificate/{version}",
        "key_id": kid,
        "organization": ORG,
        "job_id": JOB,
        "scope": dict(SCOPE) if version >= 3 else None,
        "policy": "3",
        "rules_version": "missions/3+1.0.0",
        "issued_at": "2026-01-02T00:00:00Z",
        "closed_at": "2026-01-01T00:00:00Z",
        "contract_digest": "a" * 64,
        "manifest_digest": "b" * 64,
        "snapshot_digest": "c" * 64,
        "evidence_digest": "d" * 64,
        "event_count": str(checked),
        "journal_offset": str(checked),
        "decision": "accept" if valid else "reject",
        "checks": checks,
        "rules": {"minimum_coverage": minimum},
        "coverage_lower": {"num": str(checked - bad), "den": str(n)},
        "coverage_upper": {"num": str(n), "den": str(n)},
        "cost_lower_micros": "0",
        "cost_upper_micros": None,
        "ledger_complete": False,
    } | ({"guarantee": guarantee} if guarantee else {})


def combinations():
    for groups, prior, minimum in CASES:
        possibilities = [
            [(t, k) for t in range(len(ids) + 1) for k in range(t + 1)] for ids, _, _ in groups
        ]
        for counts in product(*possibilities):
            states, parts = [], []
            for (ids, tol, alpha), (t, k) in zip(groups, counts, strict=True):
                states.append(reference(len(ids), tol, Fraction(alpha), t, k, prior))
                parts.append(
                    {
                        "name": ids,
                        "population": str(len(ids)),
                        "tolerance": str(tol),
                        "checked": str(t),
                        "defects": str(k),
                        "risk_limit": alpha,
                    }
                )
            n = sum(len(ids) for ids, _, _ in groups)
            yield (
                minimum,
                {
                    "kind": "statistical",
                    "method": "stratified_ppr_v1",
                    "risk_limit": "0.2",
                    "prior_a": str(prior[0]),
                    "prior_b": str(prior[1]),
                    "population": str(n),
                    "tolerance": str(n - ceil(n * Fraction(minimum))),
                    "checked": str(sum(t for t, _ in counts)),
                    "defects": str(sum(k for _, k in counts)),
                    "state": joint(states),
                    "seed_digest": "a" * 64,
                    "strata": parts,
                },
            )


def negative(claims):
    for key, value in (
        ("method", "ppr_confidence_sequence"),
        ("state", "proved"),
        ("seed_digest", None),
        ("seed_digest", "x" * 64),
        ("risk_limit", "0.199999999"),
        ("prior_a", "0"),
        ("prior_b", "1000001"),
        ("tolerance", "2"),
        ("checked", "3"),
        ("defects", "1"),
        ("population", "7"),
        ("strata", []),
    ):
        changed = deepcopy(claims)
        changed["guarantee"][key] = value
        yield key, changed
    for key, value in (
        ("name", "ef"),
        ("name", ""),
        ("risk_limit", "0.180000001"),
        ("risk_limit", "0.0"),
        ("risk_limit", "0.179999999"),
        ("checked", "5"),
        ("defects", "1"),
        ("population", "3"),
        ("tolerance", "2"),
        ("checked", "02"),
        ("population", 4),
        ("tolerance", True),
    ):
        changed = deepcopy(claims)
        changed["guarantee"]["strata"][0][key] = value
        yield "group_" + key, changed
    changed = deepcopy(claims)
    changed["guarantee"]["strata"][0].update(checked="1", defects="2")
    changed["guarantee"]["strata"][1].update(checked="2")
    changed["guarantee"].update(checked="3", defects="2", state="refuted")
    changed["checks"].update(sample_audit=False, contract=False)
    changed["decision"] = "reject"
    yield "impossible_subcounts", changed
    for key in ("replay", "closed", "not_revoked", "sample_audit"):
        changed = deepcopy(claims)
        del changed["checks"][key]
        yield "missing_" + key, changed


def python_checks(document, registry, expected):
    def accepted(fn, trust):
        try:
            result = fn(document, trust, **expected)
        except ValueError:
            return False
        assert result["signature_valid"] and result["current_validity"] == "unknown"
        assert result["claims"] == json.loads(b64decode(document["payload"]))
        return True

    return [
        accepted(dsse.verify, registry),
        accepted(verify_certificate_offline, registry.model_dump()),
    ]


def node_checks(records, registry):
    if not os.getenv("AIS_TEST_NODE_VERIFY") and not Path("sdk/typescript/dist/verify.js").exists():
        return
    js = """
        import {verifyCertificateOffline} from './sdk/typescript/dist/verify.js'
        import {readFileSync} from 'node:fs'
        const {records, registry}=JSON.parse(readFileSync(0,'utf-8'))
        const results=[];
        for (const [doc, expected] of records) {
          try {
            const r=await verifyCertificateOffline(doc,registry,expected)
            results.push(r.signature_valid && r.current_validity==="unknown")
          } catch { results.push(false) }
        }
        console.log(JSON.stringify(results))
    """
    result = subprocess.run(
        ["node", "--input-type=module", "-e", js],
        input=json.dumps({"records": records, "registry": registry.model_dump()}).encode(),
        capture_output=True,
        check=True,
        timeout=30,
    )
    for actual, (_, _, expected, name) in zip(json.loads(result.stdout), records, strict=True):
        assert actual == expected, name


def test_five_profiles_all_count_vectors_and_inconsistent_signed_claims():
    signer, registry, kid = fixture_keys()
    records = []
    states = set()
    for claims in [vector(i, kid) for i in range(1, 5)] + [
        vector(5, kid, g, minimum) for minimum, g in combinations()
    ]:
        expected = {"organization": ORG, "job_id": JOB, "scope": claims["scope"]}
        doc = wire(claims, signer)
        assert dsse.sign(claims, signer, registry).model_dump() == doc
        assert python_checks(doc, registry, expected) == [True, True]
        records.append((doc, expected, True, claims["schema_version"]))
        if claims["schema_version"].endswith("/5"):
            states.add(claims["guarantee"]["state"])
    assert states == {"proved", "refuted", "continue", "certified"}
    g = next(g for _, g in combinations() if g["state"] == "certified")
    assert g["checked"] == "4" and g["defects"] == "0"
    example = vector(5, kid, g)
    expected = {"organization": ORG, "job_id": JOB, "scope": SCOPE}
    for reason, changed in negative(example):
        with pytest.raises(ValueError):
            dsse.sign(changed, signer, registry)
        doc = wire(changed, signer)
        assert python_checks(doc, registry, expected) == [False, False], reason
        records.append((doc, expected, False, reason))
    for field in ("revision", "data_version", "rule_version", "observer", "separation"):
        scope = SCOPE | {
            field: "distinct_member" if field == "separation" else "9" * len(SCOPE[field])
        }
        doc = wire(example | {"scope": scope}, signer)
        assert python_checks(doc, registry, expected) == [False, False]
        records.append((doc, expected, False, "wrong_" + field))
    node_checks(records, registry)


@pytest.mark.parametrize("verdict", ["continue", "refuted", "certified", "proved"])
def test_online_comparison_with_frozen_draw(api, monkeypatch, verdict):
    from fastapi.testclient import TestClient

    from backend import sampling
    from backend.core import issue
    from backend.main import app
    from backend.modules import certification as service

    signer, registry, _ = fixture_keys(api.org)
    monkeypatch.setattr(service, "signing_key", lambda: signer)
    monkeypatch.setattr(service, "public_registry", lambda conn, org: registry)
    monkeypatch.setattr(service.issuers, "configured", lambda: False)
    seed = bytes([5]) * 32
    monkeypatch.setattr(
        sampling,
        "start",
        lambda body: {
            "seed": seed.hex(),
            "seed_digest": sha256(seed).hexdigest(),
        },
    )
    kid, key = issue(api.org, "observer", ["audit"])
    large = [f"a{k}" for k in range(20)]
    artifacts = {item: sha256(item.encode()).hexdigest() for item in large + ["b", "z"]}
    spec = {
        "observer": kid,
        "request_id": "p",
        "consent": True,
        "critical": ["z"],
        "risk_limit": "0.2",
        "minimum_coverage": "0.5",
        "campaign": {
            "family": "f",
            "revision": "batch1",
            "budget": "0.2",
            "criterion_sha256": "a" * 64,
            "artifacts": artifacts,
        },
        "strata": {
            "large": {"items": large, "risk": "0.18", "tolerance": 10},
            "single": {"items": ["b"], "risk": "0.02", "tolerance": 0},
        },
    }

    def post(path, body=None, code=200):
        return api("POST", "audit/" + path, body, modules=("audit",), code=code)

    job = post("prepare", spec)
    path = job["id"]
    order = sorted(large + ["b"], key=lambda item: sha256(seed + item.encode()).digest())
    assert post(path + "/start")["next_items"] == order[:20]
    assert order[0] == "b"
    length = {"continue": 0, "refuted": 1, "certified": 6, "proved": 21}[verdict]
    event = {
        "event_id": "audit",
        "job_id": path,
        "scope": job["scope"],
        "data": {
            "items": [
                {
                    "item": name,
                    "status": "failed" if name == "b" and verdict == "refuted" else "success",
                    "sha256": artifacts[name],
                }
                for name in order[:length] + ["z"]
            ]
        },
    }
    with TestClient(app, headers={"X-API-Key": key}) as client:
        assert client.post("/v1/audit/observe", json=event).status_code == 200
    final = post(path + "/finalize")
    assert final["certification"]["state"] == verdict
    original = post(path + "/certificate")
    claims = json.loads(b64decode(original["payload"]))
    assert claims["schema_version"] == "ais.mission-certificate/5"
    assert claims["guarantee"]["state"] == verdict
    assert claims["checks"]["critical"] is True
    assert post(path + "/check", original)["current_validity"] == "current"
    expected = {"organization": api.org, "job_id": path, "scope": job["scope"]}
    documents = [(original, expected, True, verdict)]
    # Structurally valid digests and another consistent allocation cannot be
    # distinguished from the issuer's real precommitment by an offline signature.
    for field in ("seed_digest", "name", "risk_limit"):
        changed = deepcopy(claims)
        if field == "seed_digest":
            changed["guarantee"][field] = "f" * 64
        else:
            changed["guarantee"]["strata"][1][field] = "third" if field == "name" else "0.01"
        rewritten = wire(changed, signer)
        assert python_checks(rewritten, registry, expected) == [True, True]
        assert post(path + "/check", rewritten)["current_validity"] == "inconsistent"
        documents.append((rewritten, expected, True, field))
    node_checks(documents, registry)
