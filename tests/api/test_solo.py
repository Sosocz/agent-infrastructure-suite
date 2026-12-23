"""D-14 from account creation to independent verification of the signed scope."""

import json
import os
import subprocess
from uuid import uuid4

import pytest
from ais_client.verify import verify_certificate_offline

from tests.api.test_accounts import signup
from tests.api.test_security import invite


@pytest.mark.parametrize("product", ["audit", "verify"])
@pytest.mark.parametrize("mode", ["solo", "distinct", "operator_manager", "operator_observer"])
def test_separation(web, monkeypatch, tmp_path, product, mode):
    from backend.admin import run
    from backend.core import issue

    solo = mode == "solo"
    mixed = mode.startswith("operator_")

    tmp_path.chmod(0o700)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(tmp_path))
    monkeypatch.setenv("AIS_SIGNING_RING", uuid4().hex)
    _, owner, org = signup(web)
    run(["signing-key", "init"])
    actor = owner
    if mode == "distinct":
        member = signup(web)
        invite(web, owner, org, member, "developer")
        actor = member[1]

    def key(role, session):
        return web(
            "POST",
            f"orgs/{org}/api-keys",
            {"name": role, "role": role, "modules": [product]},
            session=session,
        )

    if mode == "operator_manager":
        _, manager = issue(org, "manager", [product])
    else:
        manager = key("manager", owner)["key"]
    if mode == "operator_observer":
        kid, secret = issue(org, "observer", [product])
        observer = {"id": kid, "key": secret}
    else:
        observer = key("observer", actor)
    author = key("agent", owner)["key"]
    web("GET", f"orgs/{org}/api-keys", key=author, code=401)
    web(
        "POST",
        f"orgs/{org}/api-keys",
        {"name": "new", "role": "observer", "modules": [product]},
        key=author,
        code=401,
    )
    artifacts = {"a": "a" * 64, "b": "b" * 64}
    manifest = {"criterion_sha256": "d" * 64, "revision": "r1", "artifacts": artifacts}
    p = {"request_id": "prep", "observer": observer["id"]}
    if product == "verify":
        p.update(manifest)
    else:
        p.update(
            consent=True,
            minimum_coverage="0.5",
            risk_limit="0.05",
            campaign=manifest | {"family": "f", "budget": "0.05"},
        )

    def post(path, data=None, k=manager, code=200):
        return web("POST", product + "/" + path, data, key=k, code=code)

    if solo or mixed:
        post("prepare", p, code=422)
    post("prepare", p | {"mixed_issuer_ack": 1}, code=422)
    post("prepare", p | {"mixed_issuer_ack": not mixed, "solo": solo}, code=422)
    p["mixed_issuer_ack"] = mixed
    post("prepare", p | {"solo": "true"}, code=422)
    post("prepare", p | {"solo": not solo}, code=422)
    p["solo"] = solo
    post("prepare", p, k=author, code=403)
    result = post("prepare", p)
    level = "same_member_explicit" if solo else "distinct_member"
    if mixed:
        level = "mixed_issuer_explicit"
        post("prepare", p | {"mixed_issuer_ack": False}, code=409)
    scope = result["scope"]
    assert scope["separation"] == level and scope["observer"] == observer["id"]
    job = result["id"]
    post("prepare", p | {"solo": not solo}, code=409)
    if product == "audit":
        post(job + "/start")
    event = {
        "scope": scope,
        "event_id": "e",
        "job_id": job,
        "data": {
            "items": [{"item": k, "status": "success", "sha256": v} for k, v in artifacts.items()]
        },
    }
    wrong = scope | {"separation": "operator_issued"}
    post("observe", event | {"scope": wrong}, observer["key"], 409)
    post("observe", event, observer["key"])
    assert post(job + "/finalize")["decision"] == "accept"
    cert = post(job + "/certificate")
    trust = run(["trust-export", org])
    expected = {"organization": org, "job_id": job, "scope": scope}
    claims = verify_certificate_offline(cert, trust, **expected)["claims"]
    assert claims["scope"] == scope
    assert claims["schema_version"] == "ais.mission-certificate/" + (
        "4" if product == "audit" else "3"
    )
    with pytest.raises(ValueError):
        verify_certificate_offline(cert, trust, **(expected | {"scope": wrong}))
    if os.getenv("AIS_TEST_NODE_VERIFY") == "1":
        subprocess.run(
            ["node", "research/integration/solo.mjs"],
            input=json.dumps([cert, trust, expected]),
            text=True,
            check=True,
            timeout=15,
        )
