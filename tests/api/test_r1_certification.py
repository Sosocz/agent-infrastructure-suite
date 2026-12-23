from uuid import uuid4


def create(api, items, minimum="1", rules=None, **extra):
    job = api("POST", "jobs", {"items": items, **extra})["id"]
    api("POST", "contracts", {"job_id": job, "minimum_coverage": minimum, **(rules or {})})
    return job


def emit(api, job, items, **kw):
    return api(
        "POST",
        "events",
        {"job_id": job, "event_id": uuid4().hex, "data": {"items": items}},
        role="observer",
        **kw,
    )


def proof(key, digit="a"):
    return {"item": key, "status": "success", "sha256": digit * 64}


def test_reproduction_example_and_revocation(api):
    job = create(api, {"A": 9, "B": 5, "C": 5}, "0.5")
    root = f"jobs/{job}"
    spec = {"prices": {"A": 5, "B": 4, "C": 4}, "available_micros": 7}
    plan = api("POST", root + "/inspection-plan", spec)
    assert (
        plan["items"] == ["B", "C"]
        and plan["cost_micros"] == 8
        and not plan["within_declared_allowance"]
    )
    api("GET", root + "/certificate", role="reader", code=403)
    api("GET", root + "/certificate", modules=("contracts",), code=403)
    api("GET", root + "/certificate", tenant=uuid4().hex, code=404)
    emit(api, job, [proof("B"), proof("C")])
    assert api("GET", root + "/certificate")["decision"] == "pending"
    original = api("POST", root + "/close")
    cert = api("GET", root + "/certificate")
    assert cert["decision"] == "accept" and cert["checks"]["replay"]
    api("POST", root + "/revoke-certificate", {"reason": "obsolete"})
    revoked = api("GET", root + "/certificate")
    assert revoked["decision"] == "reject" and revoked["snapshot"] == cert["snapshot"]
    assert original == api("POST", root + "/close")
    api("POST", root + "/inspection-plan", spec, code=409)


def test_scope_conflicts_and_mandatory_checks(api):
    scope = {"revision": "r1", "data_version": "d", "rule_version": "v1"}
    job = create(api, {"x": 4, "y": 1}, "0.2", critical=["x"], scope=scope)
    root = f"jobs/{job}"
    emit(api, job, [proof("x")], code=409)
    plan = api("POST", root + "/inspection-plan", {"prices": {"x": 35, "y": 1}})
    assert plan["items"] == ["x"]
    event = {
        "scope": scope,
        "job_id": job,
        "event_id": "obs",
        "data": {"items": [proof("x"), proof("x", "b"), proof("y")]},
    }
    api("POST", "events", event, role="observer")
    cert = api("GET", root + "/certificate")
    assert cert["coverage"]["conflicts"] == ["x"] and cert["decision"] == "pending"
    assert cert["coverage"]["verified_weight"] == 1
    assert api("POST", root + "/inspection-plan", {"prices": {}})["status"] == "resolve_conflicts"
    assert not api("POST", root + "/close")["contract"]["valid"]
    assert api("GET", root + "/replay")["matches"]


def test_impossible_is_not_a_failed_attempt(api):
    job = create(api, {"x": 85, "y": 5, "z": 10}, "0.95")
    root = f"jobs/{job}"
    impossible = {"item": "y", "status": "impossible_for_epoch"}
    api(
        "POST",
        "events",
        {"job_id": job, "event_id": "a", "data": {"items": [impossible]}},
        role="agent",
        code=403,
    )
    emit(api, job, [proof("x"), impossible, {"item": "z", "status": "failed"}])
    cert = api("GET", root + "/certificate")
    assert cert["report"]["threshold_state"] == "unknown"
    assert cert["coverage"]["coverage_lower"] == {"num": "17", "den": "20"}
    assert cert["coverage"]["coverage_upper"] == {"num": "19", "den": "20"}
    emit(api, job, [{"item": "z", "status": "impossible_for_epoch"}])
    assert api("GET", root + "/certificate")["decision"] == "pending"
    assert api("POST", root + "/close")["contract"]["decision"] == "reject"
    assert api("GET", root + "/certificate")["decision"] == "reject"


def test_reconciled_sources_are_authenticated_and_sealed(api):
    from fastapi.testclient import TestClient

    from backend.core import issue
    from backend.main import app

    sources = [issue(api.org, "observer") for _ in range(2)]
    job = create(
        api, {"x": 1}, rules={"maximum_cost_micros": 200}, expected_sources=[k for k, _ in sources]
    )
    root = f"jobs/{job}"
    emit(api, job, [proof("x")])
    charge = {
        "charge_id": "usage",
        "category": "tool",
        "amount_micros": 100,
        "attempt": "one",
        "basis": "billed",
        "outcome": "success",
    }
    batch = {
        "job_id": job,
        "event_id": "bill",
        "data": {"charges": [charge], "reconciliation": "final"},
    }
    api("POST", "events", batch, role="observer", code=409)
    with TestClient(app) as c:
        for index, (_, key) in enumerate(sources):

            def send(payload, key=key):
                return c.post("/v1/events", json=payload, headers={"X-API-Key": key})

            assert send(batch).status_code == 200
            assert send(batch).json()["duplicate"]
            assert send(batch | {"event_id": "new"}).status_code == 409
            cert = api("GET", root + "/certificate")
            bill = cert["ledger"]
            assert bill["known_charges_settled"] and bill["ledger_complete"] == bool(index)
            assert bill["cost_upper_micros"] == (200 if index else None)
    assert api("POST", root + "/close")["contract"]["valid"]
    assert api("GET", root + "/certificate")["decision"] == "accept"


def test_vintage_replay_preserved(api, db):
    from backend.core import Context

    job = create(api, {"x": 1})
    with db.begin() as conn:
        ctx = Context(conn, api.org, "fixture", "manager", [])
        ctx.sql("SELECT set_config('suite.org',:org,true)")
        row = ctx.get("job", job, lock=True)
        body = row["body"]
        body["policy"] = 2
        body.pop("scope")
        body.pop("expected_sources")
        ctx.save(row, body)
    emit(api, job, [proof("x"), proof("x", "c")])
    assert api("POST", f"jobs/{job}/close")["validated"] == 1
    report = api("GET", f"jobs/{job}/replay")
    assert report["matches"] and report["rules_version"] == "missions/2+1.0.0"
    api("GET", f"jobs/{job}/certificate", code=409)
    api("POST", f"jobs/{job}/certificate/export", code=409)
    assert api("GET", f"jobs/{job}/replay") == report


def test_review_targets_current_outputs(api):
    scope = {"revision": "r1", "data_version": "d", "rule_version": "v1"}
    job = create(api, {"x": 1, "y": 1}, rules={"human_review": True}, scope=scope)
    root = f"jobs/{job}"
    event = {"scope": scope, "job_id": job}
    api(
        "POST",
        "events",
        event | {"event_id": "o", "data": {"items": [proof("x")]}},
        role="observer",
    )
    token = api("GET", root + "/certificate")["review_digest"]
    review = event | {"event_id": "r", "data": {"review": True, "review_digest": token}}
    api("POST", "events", review, role="reviewer")
    api(
        "POST",
        "events",
        event | {"event_id": "p", "data": {"items": [proof("y")]}},
        role="observer",
    )
    assert api("POST", "events", review, role="reviewer")["duplicate"]
    api("POST", "events", review | {"event_id": "new"}, role="reviewer", code=409)
    cert = api("GET", root + "/certificate")
    assert "review" in cert["report"]["violations"]
    assert token != cert["review_digest"]
    api(
        "POST",
        "events",
        review
        | {"event_id": "new", "data": {"review": True, "review_digest": cert["review_digest"]}},
        role="reviewer",
    )
    assert api("POST", root + "/close")["contract"]["valid"]
    assert api("GET", root + "/certificate")["decision"] == "accept"


def test_partial_ledger_never_certifies_budget(api):
    job = create(api, {"x": 1}, rules={"maximum_cost_micros": 100})
    root = f"jobs/{job}"
    emit(api, job, [proof("x")])
    charge = {
        "charge_id": "usage",
        "category": "tool",
        "amount_micros": 100,
        "attempt": "one",
        "basis": "billed",
        "outcome": "success",
    }
    api(
        "POST",
        "events",
        {"job_id": job, "event_id": "fee", "data": {"charges": [charge]}},
        "observer",
    )
    api("POST", "economics/budgets", {"job_id": job, "limit_micros": 100})
    assert api("GET", f"economics/jobs/{job}")["budget_state"] == "unknown"
    assert api("POST", root + "/close")["contract"]["valid"]
    result = api("GET", root + "/certificate")
    assert result["checks"]["budget"] is None and result["decision"] == "pending"
    assert result["confirmed_micros_per_validated_item"] is None


def test_independent_failure_dominates_conflict(api):
    job = create(api, {"x": 1}, rules={"maximum_cost_micros": 0})
    root = f"jobs/{job}"
    emit(api, job, [proof("x"), proof("x", "c")])
    charge = {
        "charge_id": "usage",
        "category": "tool",
        "amount_micros": 1,
        "attempt": "one",
        "basis": "billed",
        "outcome": "success",
    }
    api(
        "POST",
        "events",
        {"job_id": job, "event_id": "fee", "data": {"charges": [charge]}},
        "observer",
    )
    result = api("GET", root + "/certificate")
    assert result["checks"]["budget"] is False
    assert result["checks"]["consistent_evidence"] is None
    assert result["decision"] == "reject"


def test_f1_no_reversible_rejection(api):
    for critical, minimum in [([], "1"), (["a"], "0.5"), (["a"], "1")]:
        job = create(api, {"a": 1, "b": 1}, minimum, critical=critical)
        root = f"jobs/{job}"
        emit(api, job, [{"item": "a", "status": "impossible_for_epoch"}])
        before = api("GET", root + "/certificate")
        assert before["report"]["decision"] == "unknown"
        assert before["decision"] == "pending"
        assert before["report"]["threshold_state"] == ("fail" if minimum == "1" else "unknown")
        assert (
            api("POST", root + "/inspection-plan", {"prices": {"b": 1}})["status"] == "infeasible"
        )
        emit(api, job, [proof("a")])
        after = api("GET", root + "/certificate")
        assert after["coverage"]["conflicts"] == ["a"]
        assert after["report"]["decision"] == "unknown"
        assert after["decision"] == "pending"
        assert api("POST", root + "/close")["contract"]["decision"] == "reject"
        assert api("GET", root + "/certificate")["decision"] == "reject"
        assert api("GET", root + "/replay")["matches"]
