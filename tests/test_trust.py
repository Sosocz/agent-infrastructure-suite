from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from sqlalchemy import text


def create(api, n=1, **kwargs):
    return api("POST", "coverage/jobs", {"items": {str(i): 1 for i in range(n)}}, **kwargs)["id"]


def event(job, n=1, eid="e"):
    return {
        "job_id": job,
        "event_id": eid,
        "agent_id": "bot",
        "data": {
            "items": [
                {"item": str(i), "status": "success", "sha256": "e" * 64, "format": "json"}
                for i in range(n)
            ]
        },
    }


def test_auth_modules_and_isolation(api, db):
    api("GET", "jobs", role=None, code=401)
    job = create(api)
    api("GET", f"coverage/jobs/{job}", tenant=uuid4().hex, code=404)
    api("GET", f"economics/jobs/{job}", modules=("coverage",), code=403)
    api("POST", f"coverage/jobs/{job}/close", role="agent", code=403)
    api(
        "POST",
        "coverage/events",
        event(job) | {"organization_id": "other"},
        role="observer",
        code=422,
    )
    api("POST", "coverage/events", event(job) | {"role": "observer"}, role="agent", code=422)
    bad = api("POST", "events", event(job) | {"secret": "never_log_me"}, role="agent", code=422)
    assert "never_log_me" not in str(bad)
    with db.begin() as conn:
        assert conn.scalar(text("select count(*) from resources where id=:id"), {"id": job}) == 0
    assert api("GET", "jobs")[0]["id"] == job


def test_revoke(api):
    from fastapi.testclient import TestClient

    from backend.core import issue, revoke
    from backend.main import app

    kid, key = issue(api.org, "reader")
    with TestClient(app) as c:
        headers = {"X-API-Key": key}
        response = c.get("/v1/jobs", headers=headers)
        assert response.status_code == 200
        revoke(kid)
        response = c.get("/v1/jobs", headers=headers)
        assert response.status_code == 401


def test_ten_missing_despite_claim_repeat_and_close(api):
    job = create(api, 100)
    path = f"coverage/jobs/{job}"
    api("POST", "events", event(job, 100), role="agent")
    assert api("GET", path)["validated"] == 0
    e = event(job, 90)
    api("POST", "coverage/events", e, role="observer")
    api("POST", "coverage/events", event(job, 91), role="observer", code=409)
    assert api("GET", path + "/missing")["items"] == [str(i) for i in range(90, 100)]
    r = api("POST", path + "/close")
    assert (r["status"], r["validated"], r["claimed"]) == ("incomplete", 90, 100)
    assert api("POST", "coverage/events", e, role="observer")["duplicate"]
    api("POST", "coverage/events", event(job, 100, "late"), role="observer", code=409)
    assert api("POST", path + "/close") == r


def test_bad_proof_and_unknown_obligation(api):
    api("POST", "coverage/jobs", {"items": {"one": 0}}, code=422)
    job = create(api)
    api("POST", "events", event(job, 2), role="observer", code=422)
    bad = event(job)
    bad["data"]["items"][0].pop("sha256")
    api("POST", "events", bad, role="observer", code=422)
    assert api("GET", f"coverage/jobs/{job}")["validated"] == 0


def test_contract_requires_evidence_and_cannot_be_retrofitted(api):
    job = create(api, 100)
    ctr = api("POST", "contracts", {"job_id": job, "minimum_coverage": "1"})["id"]
    path = f"contracts/{ctr}"
    api("POST", "coverage/events", event(job, 95), role="observer")
    api("POST", "contracts", {"job_id": job}, code=409)
    assert not api("POST", path + "/validate")["valid"]
    api("POST", f"jobs/{job}/close")
    assert api("GET", path + "/violations") == {"violations": ["coverage"]}
    assert api("GET", path + "/report")["valid"] is False
    api("GET", path + "/report", tenant=uuid4().hex, code=404)


def test_standalone_contract_and_human_review(api):
    def contract(method, path, body=None, **kw):
        return api(method, path, body, modules=("contracts",), **kw)

    job = contract("POST", "jobs", {"items": {"0": 3, "1": 1}})["id"]
    cid = contract(
        "POST",
        "contracts",
        {"job_id": job, "minimum_coverage": "0.75", "human_review": True, "output_format": "json"},
    )["id"]
    contract("POST", "events", event(job), role="observer")
    review = {"event_id": "ok", "job_id": job, "data": {"review": True}}
    contract("POST", "events", review, role="agent", code=403)
    contract("POST", "events", review, role="reviewer")
    contract("POST", f"jobs/{job}/close")
    assert contract("POST", f"contracts/{cid}/validate")["valid"]


def charge(job):
    entries = []
    for i, (category, amount) in enumerate(
        [
            ("model", 12500000),
            ("tool", 4200000),
            ("infra", 2400000),
            ("model", 5100000),
            ("human", 10000000),
        ]
    ):
        entries.append(
            {
                "charge_id": str(i),
                "amount_micros": amount,
                "category": category,
                "basis": "billed",
                "attempt": str(i % 3),
                "model": "m1" if i < 3 else "m2",
                "outcome": "failed" if i == 3 else "success",
            }
        )
    return {"job_id": job, "event_id": "bill", "data": {"charges": entries}}


def test_three_attempts_two_models_no_double_charge(api):
    job = create(api)
    api("POST", "economics/budgets", {"job_id": job, "limit_micros": 34000000})
    cid = api("POST", "contracts", {"job_id": job, "maximum_cost_micros": 34000000})["id"]
    entry = charge(job)
    api("POST", "economics/events", entry, role="agent", code=403)
    api("POST", "economics/events", entry, role="observer")
    api("POST", "economics/events", entry | {"event_id": "retry"}, role="observer")
    api("POST", "events", event(job), role="observer")
    r = api("GET", f"economics/jobs/{job}")
    assert r["attempts"] == 3 and r["total_micros"] == 34200000 and r["over_budget"]
    assert r["failed_micros"] == 5100000 and r["estimated_micros"] == 0
    assert api("GET", "economics/compare")["by_model"] == {"m1": 19100000, "m2": 15100000}
    api("POST", f"jobs/{job}/close")
    assert api("GET", "economics/forecast?jobs=2")["forecast_micros"] == 68400000
    assert api("GET", f"contracts/{cid}/violations")["violations"] == ["cost"]


def test_concurrent_retries_are_atomic(api):
    job = create(api)
    api("POST", "events", event(job, eid="first"), role="observer")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(lambda _: api("POST", "events", charge(job), role="observer"), range(4))
        )
    assert sum(not r["duplicate"] for r in results) == 1
    conflict = charge(job)
    conflict["data"]["charges"][0]["amount_micros"] = 22
    api("POST", "events", conflict | {"event_id": "rewrite"}, role="observer", code=409)
    assert api("GET", f"economics/jobs/{job}")["total_micros"] == 34200000


def test_no_free_pass_for_missing_costs(api):
    job = create(api)
    cid = api("POST", "contracts", {"job_id": job, "maximum_cost_micros": 100})["id"]
    api("POST", "events", event(job), role="observer")
    api("POST", f"jobs/{job}/close")
    assert "cost_unconfirmed" in api("GET", f"contracts/{cid}/violations")["violations"]
    assert api("GET", "economics/forecast")["forecast_micros"] is None
