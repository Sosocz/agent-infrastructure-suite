from uuid import uuid4

import pytest
from ais_client import APIError, Client
from ais_client.verify import verify_certificate_offline

from tests.api.test_sdk_products import URL, transport  # noqa: F401

pytest.importorskip("jsonschema")
from integrations.verify.criteria import evaluate, prepare

PLAN = {
    "items": ["first", "second"],
    "critical": ["first"],
    "revision": "r1",
    "schema": {
        "type": "object",
        "required": ["n"],
        "properties": {"n": {"type": "integer", "minimum": 2}},
    },
}


@pytest.mark.parametrize("bad", [False, True])
def test_open_output(transport, tmp_path, monkeypatch, bad):  # noqa: F811
    from backend.admin import run
    from backend.core import issue

    tmp_path.chmod(0o700)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(tmp_path))
    monkeypatch.setenv("AIS_SIGNING_RING", uuid4().hex)
    run(["signing-key", "init"])
    org = uuid4().hex
    _, m = issue(org, "manager", ["verify"])
    public, o = issue(org, "observer", ["verify"])
    manager = Client(URL, m, transport=transport).verify
    observer = Client(URL, o, transport=transport).verify
    spec = prepare(PLAN) | {"request_id": "prior", "observer": public}
    job = manager.prepare(spec)
    with pytest.raises(APIError):
        manager.prepare(spec | {"request_id": "mix", "artifacts": {"a": "b" * 64}})
    snapshot = tmp_path / "outputs"
    snapshot.mkdir()
    assert all(r["status"] == "skipped" for r in evaluate(PLAN, job, snapshot)["data"]["items"])
    if not bad:
        (snapshot / "first.json").write_bytes(b'{"n":47}')
    (snapshot / "second.json").write_bytes(b'{"n":0}' if bad else b'{"n":2}')
    with pytest.raises(ValueError):
        evaluate(PLAN | {"critical": []}, job, snapshot)
    with pytest.raises(APIError, match="request_id_conflict"):
        manager.prepare(spec | {"criterion_sha256": "a" * 64})
    with pytest.raises(ValueError):
        prepare(PLAN | {"schema": {"type": "object", "$ref": "urn:unsupported"}})
    event = evaluate(PLAN, job, snapshot)
    assert [r["status"] for r in event["data"]["items"]] == (
        ["skipped", "failed"] if bad else ["success"] * 2
    )
    assert not observer.observe(event)["duplicate"]
    assert observer.observe(event)["duplicate"]
    with pytest.raises(APIError):
        observer.observe(event | {"data": {"items": [{"item": "second", "status": "skipped"}]}})
    (snapshot / "second.json").write_bytes(b'{"n":9}')
    with pytest.raises(APIError, match="criterion_result_fixed"):
        observer.observe(evaluate(PLAN, job, snapshot))
    verdict = manager.finalize(job["id"])["decision"]
    assert (verdict == "accept") == (not bad)
    claims = verify_certificate_offline(
        manager.certificate(job["id"]),
        run(["trust-export", org]),
        organization=org,
        job_id=job["id"],
        scope=job["scope"],
    )["claims"]
    assert (
        claims["decision"] == verdict
        and claims["scope"]["rule_version"] == spec["criterion_sha256"]
    )
