"""Check both dedicated products with no additional product grants."""

from hashlib import sha256
from uuid import uuid4

import pytest
from ais_client.verify import verify_certificate_offline


@pytest.mark.parametrize(
    "product,stratified", [("audit", False), ("verify", False), ("audit", True)]
)
def test_scoped_assurance(product, stratified, web, monkeypatch, tmp_path):
    from backend.admin import run
    from backend.core import issue

    tmp_path.chmod(0o700)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(tmp_path))
    monkeypatch.setenv("AIS_SIGNING_RING", uuid4().hex)
    run(["signing-key", "init"])
    org = uuid4().hex
    _, m = issue(org, "manager", [product])
    kid, o = issue(org, "observer", [product])
    _, other = issue(org, "observer", [product])
    _, legacy = issue(org, "observer")
    _, author = issue(org, "agent", [product])
    artifacts = {s: sha256(s.encode()).hexdigest() for s in ("a", "b", "critical")}
    manifest = {"criterion_sha256": "a" * 64, "revision": "r1", "artifacts": artifacts}
    spec = {"observer": kid, "request_id": "prep", "critical": ["critical"]}

    def post(path, data=None, key=m, code=200):
        return web("POST", product + "/" + path, data, key=key, code=code)

    if product == "audit":
        spec.update(
            consent=True,
            minimum_coverage="0.5",
            risk_limit="0.05",
            campaign=manifest | {"family": "batch", "budget": "0.05"},
        )
        if stratified:
            spec["strata"] = {
                k: {"items": [k], "risk": "0.025", "tolerance": 0} for k in ("a", "b")
            }
        post("prepare", spec | {"consent": False}, code=422)
        post("prepare", spec | {"risk_limit": "NaN"}, code=422)
    else:
        spec.update(manifest)
    post("prepare", spec, key=author, code=403)
    post("prepare", spec | {"solo": True}, code=422)
    initial = post("prepare", spec)
    assert initial["scope"]["separation"] == "operator_issued"
    assert initial["scope"]["observer"] == kid
    assert post("prepare", spec) == initial
    post("prepare", spec | {"critical": []}, code=422 if stratified else 409)
    job = initial["id"]
    event = {
        "scope": initial["scope"],
        "job_id": job,
        "event_id": "e",
        "data": {
            "items": [{"item": k, "status": "success", "sha256": v} for k, v in artifacts.items()]
        },
    }
    for path in ("events", "coverage/events", "economics/events"):
        web("POST", path, event, key=legacy, code=422)
        original = {k: event["scope"][k] for k in ("revision", "rule_version", "data_version")}
        web("POST", path, event | {"scope": original}, key=legacy, code=404)
    post("observe", event, key=m, code=403)
    post("observe", event, key=other, code=403)
    if product == "audit":
        post("observe", event, key=o, code=409)
        assert post(job + "/start")["campaign"]["remaining"] == "0"
        post(job + "/start", code=409)
    post("observe", event | {"scope": event["scope"] | {"revision": "r2"}}, key=o, code=409)
    post(
        "observe",
        event | {"data": {"items": [{"item": "a", "status": "success", "sha256": "0" * 64}]}},
        key=o,
        code=409,
    )
    assert post("observe", event, key=o) == {"duplicate": False}
    assert post("observe", event, key=o) == {"duplicate": True}
    assert web("GET", product + "/" + job + "/status", key=m)["unresolved"] == []
    assert post(job + "/finalize")["decision"] == "accept"
    signed = post(job + "/certificate")
    trust = run(["trust-export", org])
    result = verify_certificate_offline(
        signed, trust, organization=org, job_id=job, scope=initial["scope"]
    )
    assert result["claims"]["decision"] == "accept"
    if stratified:
        import json
        import subprocess
        from copy import deepcopy

        from backend.attestations import check_semantics

        program = """
        import {verifyCertificateOffline} from './sdk/typescript/dist/verify.js'
        import {readFileSync} from 'node:fs'
        const {doc, registry, expected} = JSON.parse(readFileSync(0,'utf-8'))
        await verifyCertificateOffline(doc, registry, expected)
        """
        subprocess.run(
            ["node", "--input-type=module", "-e", program],
            input=json.dumps(
                {
                    "doc": signed,
                    "registry": trust,
                    "expected": {"organization": org, "job_id": job, "scope": initial["scope"]},
                }
            ),
            text=True,
            check=True,
            timeout=20,
        )
        claims = deepcopy(result["claims"])
        assert claims["schema_version"] == "ais.mission-certificate/5"
        claims["guarantee"]["strata"][0]["risk_limit"] = "0.026"
        with pytest.raises(ValueError, match="invalid_partition"):
            check_semantics(claims)
    assert ("guarantee" in result["claims"]) == (product == "audit")
    assert post(job + "/check", signed)["current_validity"] == "current"
    post(job + "/revoke", {"reason": "review"})
    assert post(job + "/check", signed)["current_validity"] == "revoked"
    post(job + "/certificate", code=409)


def test_missing_critical_prevents_acceptance(web):
    from backend.core import issue

    org = uuid4().hex
    _, manager = issue(org, "manager", ["audit"])
    kid, observer = issue(org, "observer", ["audit"])
    artifacts = {"a": "a" * 64, "b": "b" * 64, "c": "c" * 64}
    spec = {
        "request_id": "test",
        "observer": kid,
        "critical": ["c"],
        "consent": True,
        "minimum_coverage": "0.5",
        "risk_limit": "0.05",
        "campaign": {
            "family": "sample",
            "revision": "r1",
            "criterion_sha256": "d" * 64,
            "budget": "0.05",
            "artifacts": artifacts,
        },
    }
    job = web("POST", "audit/prepare", spec, key=manager)
    base = "audit/" + job["id"]
    web("POST", base + "/start", key=manager)
    web(
        "POST",
        "audit/observe",
        {
            "scope": job["scope"],
            "event_id": "partial",
            "job_id": job["id"],
            "data": {
                "items": [
                    {"item": k, "status": "success", "sha256": artifacts[k]} for k in ("a", "b")
                ]
            },
        },
        key=observer,
    )
    report = web("POST", base + "/finalize", key=manager)
    assert report["decision"] == "reject" and report["checks"]["critical"] is False
