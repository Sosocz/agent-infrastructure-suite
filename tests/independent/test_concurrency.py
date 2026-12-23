"""T05. Concurrent API requests share a real PostgreSQL database, no network services."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text


def race(client, paths, headers, bodies):
    gate = Barrier(len(paths), timeout=15)

    def send(args):
        path, body = args
        gate.wait()
        return client.post("/v1/" + path, headers=headers, json=body).status_code

    with ThreadPoolExecutor(len(paths)) as pool:
        return sorted(pool.map(send, zip(paths, bodies, strict=True)))


def test_last_monthly_slot_atomic_across_requests(db, monkeypatch):
    from backend import billing
    from backend.core import issue
    from backend.main import app

    org = uuid4().hex
    headers = {"X-API-Key": issue(org, "manager")[1]}
    monkeypatch.setitem(billing.DEFAULT_PLANS["free"], "requests_per_month", 1)
    with TestClient(app) as client:
        statuses = race(client, ["jobs"] * 8, headers, [{"items": {str(i): 1}} for i in range(8)])
        assert statuses == [200] + [429] * 7
    with db.begin() as conn:
        conn.execute(text("select set_config('suite.org',:org,true)"), {"org": org})
        for table in ("resources", "usage_log"):
            assert (
                conn.scalar(text(f"SELECT count(*) FROM {table} WHERE org=:org"), {"org": org}) == 1
            )
        rows = conn.execute(
            text("SELECT module,count FROM usage_counters WHERE org=:org"), {"org": org}
        )
        assert dict(rows.all()) == {"*": 1, "missions": 1}


def test_only_one_contract_and_one_random_draw_survive_concurrent_requests(api):
    from backend.core import issue
    from backend.main import app

    with TestClient(app) as client:
        job = api("POST", "jobs", {"items": {"a": 1, "b": 1}})["id"]
        manager = {"X-API-Key": issue(api.org, "manager")[1]}
        policy = {
            "job_id": job,
            "minimum_coverage": "0.5",
            "certification": {"mode": "statistical", "risk_limit": "0.05"},
        }
        assert race(client, ["contracts"] * 6, manager, [policy] * 6) == [200] + [409] * 5
        path = f"contracts/{job}/audit/start"
        assert race(client, [path] * 6, manager, [None] * 6) == [200] + [409] * 5
        states = [api("GET", f"contracts/{job}/audit") for _ in range(2)]
        assert states[0]["seed"] == states[1]["seed"]
        assert states[0]["next_items"] == states[1]["next_items"]


def test_closure_and_retries_have_a_single_replayable_snapshot(api):
    from backend.core import issue
    from backend.main import app

    with TestClient(app) as client:
        key = {"X-API-Key": issue(api.org, "manager")[1]}
        observer = {"X-API-Key": issue(api.org, "observer")[1]}
        for _ in range(5):
            job = api("POST", "jobs", {"items": {"doc": 1}})["id"]
            payload = {
                "job_id": job,
                "event_id": "ev",
                "data": {"items": [{"item": "doc", "status": "success", "sha256": "c" * 64}]},
            }
            gate = Barrier(6, timeout=15)

            def submit(i, gate=gate, payload=payload, job=job):
                gate.wait()
                if i % 2:
                    return client.post("/v1/events", headers=observer, json=payload)
                return client.post(f"/v1/jobs/{job}/close", headers=key)

            with ThreadPoolExecutor(6) as pool:
                results = list(pool.map(submit, range(6)))
            snapshots = [r.json() for r in results[::2]]
            assert all(r.status_code == 200 for r in results[::2])
            assert snapshots[0] == snapshots[1] == snapshots[2]
            assert snapshots[0]["validated"] in {0, 1}
            applied = snapshots[0]["validated"] == 1
            assert all(r.status_code == (200 if applied else 409) for r in results[1::2])
            if applied:
                assert sum(not r.json()["duplicate"] for r in results[1::2]) == 1
            assert api("GET", f"jobs/{job}/replay")["matches"]


def test_org_limit_is_shared_across_keys_not_tenants(db, monkeypatch):
    from backend import billing
    from backend.core import issue
    from backend.main import app

    monkeypatch.setattr(billing, "window_second", lambda ctx: 772)
    monkeypatch.setenv("AIS_RATE_KEY_PER_SECOND", "2")
    monkeypatch.setenv("AIS_RATE_ORG_PER_SECOND", "3")
    org = uuid4().hex
    tenants = [org, org, uuid4().hex]
    headers = [{"X-API-Key": issue(t, "manager")[1]} for t in tenants]
    gate = Barrier(12, timeout=15)
    with TestClient(app) as client:

        def send(i):
            gate.wait()
            return client.post("/v1/jobs", headers=headers[i % 3], json={"items": {"one": 1}})

        with ThreadPoolExecutor(12) as pool:
            responses = list(pool.map(send, range(12)))
    assert all(
        r.status_code == 200 or (r.status_code == 429 and r.headers["Retry-After"] == "1")
        for r in responses
    )
    counts = [sum(r.status_code == 200 for r in responses[i::3]) for i in range(3)]
    assert sorted(counts[:2]) == [1, 2] and counts[2] == 2


def test_issuer_rotation_and_initialization_are_atomic(db, tmp_path, monkeypatch):
    from backend import issuers
    from backend.core import issue

    tmp_path.chmod(0o700)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(tmp_path))
    monkeypatch.setenv("AIS_SIGNING_RING", uuid4().hex)
    org = uuid4().hex
    issue(org, "manager")

    def phase(action):
        gate = Barrier(3, timeout=15)

        def run(_):
            with db.begin() as conn:
                gate.wait()
                try:
                    return issuers.manage(conn, action)["kid"]
                except ValueError as exc:
                    if str(exc) != "invalid_key_transition":
                        raise
                    return None

        with ThreadPoolExecutor(3) as pool:
            return [kid for kid in pool.map(run, range(3)) if kid is not None]

    first = phase("init")
    assert len(first) == 1
    rotated = phase("rotate")
    assert len(set(rotated)) == 3
    with db.begin() as conn:
        registry = issuers.registry(conn, org)
        assert sorted(k.state for k in registry.keys) == ["active", "retired", "retired", "retired"]
        private = issuers.private(registry)
        assert any(
            k.state == "active" and k.public_key == private.public_key().public_bytes_raw().hex()
            for k in registry.keys
        )
    new_org = uuid4().hex
    issue(new_org, "manager")
    with db.begin() as conn:
        assert [k.state for k in issuers.registry(conn, new_org).keys] == ["active"]
