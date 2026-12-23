"""T09. Authentic test signatures over intentionally inconsistent statistical claims."""

import json
import subprocess
from base64 import b64decode, b64encode
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def build(api, critical_proofs):
    keys = [f"row{i}" for i in range(200)]
    items = dict.fromkeys(keys, 1) | {"a": 2, "b": 3}
    job = api(
        "POST",
        "contracts/missions",
        {
            "job": {"items": items, "critical": ["a", "b"]},
            "contract": {
                "minimum_coverage": "0.950000000000",
                "certification": {"mode": "statistical", "risk_limit": "5.000000000000E-2"},
            },
        },
    )["id"]
    api("POST", "contracts", {"job_id": job, "minimum_coverage": "0.1"}, code=409)
    draw = api("POST", f"contracts/{job}/audit/start")
    seed = bytes.fromhex(draw["seed"])
    order = sorted(keys, key=lambda x: sha256(seed + x.encode()).digest())
    assert order[:20] == draw["next_items"]
    proofs = [
        {"item": item, "sha256": sha256(item.encode()).hexdigest(), "status": "success"}
        for item in order[:98] + critical_proofs
    ]
    api(
        "POST",
        "events",
        {"job_id": job, "event_id": "batch", "data": {"items": proofs}},
        role="observer",
    )
    api("POST", f"jobs/{job}/close")
    return job


@pytest.mark.parametrize("proofs", [[], ["a"], ["b"], ["a", "a"]])
def test_one_missing_critical_prevents_certification_even_with_successful_sample(api, proofs):
    job = build(api, proofs)
    report = api("GET", f"contracts/{job}/report")
    assert report["certification"]["state"] == "certified"
    assert report["decision"] == "reject" and "critical_missing" in report["violations"]
    cert = api("GET", f"jobs/{job}/certificate")
    assert cert["checks"]["critical"] is False and cert["decision"] == "reject"


def test_v2_semantics_independent_of_valid_signature(api, monkeypatch):
    from backend import attestations as dsse
    from backend.modules import certification as service

    private = Ed25519PrivateKey.generate()
    record = {
        "organization": api.org,
        "public_key": private.public_key().public_bytes_raw().hex(),
        "state": "active",
    }
    registry = dsse.Registry(keys=[record])
    monkeypatch.setattr(service, "signing_key", lambda: private)
    monkeypatch.setattr(service, "trust_registry", lambda: registry)
    job = build(api, ["a", "b"])
    original = api("POST", f"jobs/{job}/certificate/export")
    claims = json.loads(b64decode(original["payload"]))
    assert claims["rules"]["minimum_coverage"] == "0.95"
    assert claims["guarantee"]["risk_limit"] == "0.05"
    assert claims["decision"] == "accept" and claims["checks"]["critical"]
    assert dsse.verify(original, registry, organization=api.org, job_id=job, scope=None)[
        "signature_valid"
    ]

    def resign(data):
        content = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        media = original["payloadType"].encode()
        pae = b" ".join(
            (b"DSSEv1", str(len(media)).encode(), media, str(len(content)).encode(), content)
        )
        envelope = deepcopy(original)
        envelope["payload"] = b64encode(content).decode()
        envelope["signatures"][0]["sig"] = b64encode(private.sign(pae)).decode()
        return envelope

    assert resign(claims) == original
    accepted = []
    documents = [original]
    for field, value in (
        ("checked", "0"),
        ("checked", "97"),
        ("prior_a", "0"),
        ("defects", "11"),
        ("tolerance", "11"),
        ("risk_limit", "0.0"),
        ("risk_limit", "0.3"),
        ("state", "proved"),
    ):
        modified = deepcopy(claims)
        modified["guarantee"][field] = value
        try:
            documents.append(resign(modified))
            dsse.verify(documents[-1], registry, organization=api.org, job_id=job, scope=None)
        except ValueError:
            continue
        accepted.append((field, value))
    assert not accepted, accepted
    from ais_client.verify import verify_certificate_offline

    sdk_results = []
    for envelope in documents:
        try:
            verify_certificate_offline(
                envelope, registry.model_dump(), organization=api.org, job_id=job, scope=None
            )
        except ValueError:
            sdk_results.append(False)
        else:
            sdk_results.append(True)
    assert sdk_results == [True] + [False] * 8
    if Path("sdk/typescript/dist/verify.js").exists():
        program = """
        import {verifyCertificateOffline} from './sdk/typescript/dist/verify.js'
        import {readFileSync} from 'node:fs'
        const {docs,registry,expected}=JSON.parse(readFileSync(0,'utf-8'))
        const results=await Promise.allSettled(docs.map(doc=>verifyCertificateOffline(doc,registry,expected)))
        console.log(JSON.stringify(results.map(r=>r.status==='fulfilled')))
        """
        payload = json.dumps(
            {
                "docs": documents,
                "registry": registry.model_dump(),
                "expected": {"organization": api.org, "job_id": job, "scope": None},
            }
        )
        result = subprocess.run(
            ["node", "--input-type=module", "-e", program],
            input=payload,
            text=True,
            capture_output=True,
            timeout=20,
            check=True,
        )
        assert json.loads(result.stdout) == [True] + [False] * 8
