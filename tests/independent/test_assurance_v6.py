"""Independent tests using disposable organizations in the dedicated PostgreSQL database."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


def prepare(product, observer):
    manifest = {
        "revision": "batch1",
        "criterion_sha256": "c" * 64,
        "artifacts": {"a": "a" * 64, "b": "b" * 64},
    }
    core = {"critical": ["a"], "observer": observer, "request_id": "initial"}
    if product == "verify":
        return core | manifest
    return core | {
        "campaign": manifest | {"family": "campaign", "budget": "0.05"},
        "consent": True,
        "minimum_coverage": "0.5",
        "risk_limit": "0.025",
    }


@pytest.mark.parametrize("product", ["verify", "audit"])
def test_scoped_replay_revocation_and_skipped_critical(api, product):
    from backend.core import issue, revoke
    from backend.main import app

    kid, key = issue(api.org, "observer", [product])
    outside = uuid4().hex
    foreign_id, _ = issue(outside, "observer", [product])
    other_id, _ = issue(api.org, "observer", ["verify" if product == "audit" else "audit"])
    payload = prepare(product, kid)
    opts = {"modules": (product,)}
    path = product + "/prepare"
    for invalid in [foreign_id, other_id]:
        api("POST", path, payload | {"observer": invalid}, code=422, **opts)
    result = api("POST", path, payload, **opts)
    base = product + "/" + result["id"]
    api("GET", base + "/status", tenant=outside, code=404, **opts)
    if product == "audit":
        api("POST", base + "/start", **opts)
    event = {
        "event_id": "attempt1",
        "job_id": result["id"],
        "scope": result["scope"],
        "data": {
            "items": [
                {"item": "a", "status": "skipped"},
                {"item": "b", "status": "success", "sha256": "b" * 64},
            ]
        },
    }
    with TestClient(app, headers={"X-API-Key": key}) as client:

        def send(body):
            return client.post("/v1/" + product + "/observe", json=body)

        assert send(event).json() == {"duplicate": False}
        assert send(event).json() == {"duplicate": True}
        changed = event | {
            "data": {"items": [{"item": "a", "status": "success", "sha256": "a" * 64}]}
        }
        assert send(changed).status_code == 409
        assert revoke(kid)
        assert send(event).status_code == 401
        assert send(changed | {"event_id": "attempt2"}).status_code == 401
    api("POST", path, payload | {"request_id": "next"}, code=422, **opts)
    report = api("POST", base + "/finalize", **opts)
    assert report["unresolved"] == ["a"] and report["decision"] != "accept"
    assert report["coverage"]["validated"] == 1


def test_draws_across_managers_do_not_overspend(db):
    from backend.core import issue
    from backend.main import app

    org = uuid4().hex
    kid, _ = issue(org, "observer", ["audit"])
    policy = prepare("audit", kid)
    gate = Barrier(6)

    def start(_):
        _, manager = issue(org, "manager", ["audit"])
        with TestClient(app, headers={"X-API-Key": manager}) as client:
            response = client.post("/v1/audit/prepare", json=policy)
            assert response.status_code == 200
            job = response.json()["id"]
            gate.wait(timeout=15)
            draw = client.post("/v1/audit/" + job + "/start")
            return job, draw.status_code, draw.json()

    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(start, range(6)))
    assert len({job for job, _, _ in results}) == 6
    assert sorted(code for _, code, _ in results) == [200, 200, 409, 409, 409, 409]
    assert sorted(d["campaign"]["draws"] for _, code, d in results if code == 200) == [1, 2]
    assert any(d["campaign"]["remaining"] == "0" for _, code, d in results if code == 200)
    _, manager = issue(org, "manager", ["audit"])
    with TestClient(app, headers={"X-API-Key": manager}) as client:
        renamed = policy | {"campaign": policy["campaign"] | {"family": "new", "revision": "r2"}}
        assert client.post("/v1/audit/prepare", json=renamed).status_code == 409
        again = client.post("/v1/audit/prepare", json=policy).json()
        assert client.post("/v1/audit/" + again["id"] + "/start").status_code == 409
