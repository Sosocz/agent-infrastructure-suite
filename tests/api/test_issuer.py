from uuid import uuid4

import pytest
from ais_client.verify import verify_certificate_offline

from tests.api.test_accounts import signup


def test_onboarding_rotation_and_statistical_export(web, monkeypatch, tmp_path):
    from backend import issuers
    from backend.admin import run

    tmp_path.chmod(0o700)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(tmp_path))
    monkeypatch.setenv("AIS_SIGNING_RING", uuid4().hex)
    _, user, org = signup(web)
    web("GET", f"orgs/{org}/trust", session=user, code=503)
    first = run(["signing-key", "init"])
    assert "private" not in first
    with pytest.raises(ValueError):
        run(["signing-key", "init"])
    _, new, other = signup(web)
    web("GET", f"orgs/{org}/trust", session=new, code=404)
    for session, tenant, statistical in [(user, org, False), (new, other, True)]:

        def key(role, tenant=tenant, session=session):
            return web(
                "POST",
                f"orgs/{tenant}/api-keys",
                {"name": "test", "role": role, "modules": ["coverage", "contracts", "economics"]},
                session=session,
            )["key"]

        manager = key("manager")
        job = web("POST", "jobs", {"items": {"a": 1, "b": 1}}, key=manager)["id"]
        contract = {"job_id": job}
        if statistical:
            contract.update(
                minimum_coverage="0.5",
                certification={"mode": "statistical", "risk_limit": "0.000000001"},
            )
        web("POST", "contracts", contract, key=manager)
        if statistical:
            web("POST", f"contracts/{job}/audit/start", key=manager)
        web(
            "POST",
            "events",
            {
                "job_id": job,
                "event_id": "obs",
                "data": {
                    "items": [
                        {"item": i, "status": "success", "sha256": "a" * 64} for i in ("a", "b")
                    ]
                },
            },
            key=key("observer"),
        )
        root = f"jobs/{job}"
        web("POST", root + "/close", key=manager)
        path = root + "/certificate"
        signed = web("POST", path + "/export", key=manager)
        trust = web("GET", f"orgs/{tenant}/trust", session=session)
        assert trust == run(["trust-export", tenant])
        assert trust["keys"] == [
            {"organization": tenant, "public_key": first["public_key"], "state": "active"}
        ]
        result = verify_certificate_offline(
            signed, trust, organization=tenant, job_id=job, scope=None
        )
        assert result["claims"]["decision"] == "accept"
        assert ("guarantee" in result["claims"]) == statistical

    def fail_save(*args):
        raise OSError("storage unavailable")

    with monkeypatch.context() as m:
        m.setattr(issuers, "_save", fail_save)
        with pytest.raises(OSError):
            run(["signing-key", "rotate"])
    assert run(["trust-export", other]) == trust
    second = run(["signing-key", "rotate"])
    assert second["kid"] != first["kid"]
    assert web("POST", path + "/verify", signed, key=manager)["current_validity"] == "unknown"
    run(["signing-key", "revoke", first["kid"]])
    assert web("POST", path + "/verify", signed, key=manager)["current_validity"] == "revoked"
    fresh = web("POST", path + "/export", key=manager)
    assert web("POST", path + "/verify", fresh, key=manager)["current_validity"] == "current"
    _, latest, last = signup(web)
    assert len(web("GET", f"orgs/{last}/trust", session=latest)["keys"]) == 1
    run(["signing-key", "revoke", second["kid"]])
    web("POST", path + "/export", key=manager, code=503)
