"""R15 contract modes: statistical certification never passes for exhaustive certification."""

import json
from base64 import b64decode, b64encode
from fractions import Fraction

import pytest

from backend import attestations as dsse
from backend.engines import audit
from tests.api.test_signed import issuer

N, CRITICAL = 200, ["c1", "c2"]
RISK = "0.05"


def proof(item, ok=True):
    if ok:
        return {"item": item, "status": "success", "sha256": "ab" * 32}
    return {"item": item, "status": "failed"}


def observe(api, job, items, tag, ok=True):
    data = {"items": [proof(i, ok) for i in items]}
    api("POST", "events", {"job_id": job, "event_id": tag, "data": data}, "observer")


def statistical_job(api, minimum="0.95", risk=RISK):
    items = {f"i{n:03d}": 1 for n in range(N)} | {c: 3 for c in CRITICAL}
    job = api("POST", "jobs", {"items": items, "critical": CRITICAL})["id"]
    spec = {"mode": "statistical", "risk_limit": risk}
    api("POST", "contracts", {"job_id": job, "minimum_coverage": minimum, "certification": spec})
    claims = {"items": [{"item": i, "status": "success"} for i in items]}
    api("POST", "events", {"job_id": job, "event_id": "claim", "data": claims}, "agent")
    return job


def test_atomic_contract_creation(api):
    route = "contracts/missions"
    policy = {"mode": "statistical", "risk_limit": "0.05"}
    spec = {
        "job": {"items": {"a": 1, "b": 2}},
        "contract": {"minimum_coverage": "0.5", "certification": policy},
    }
    api("POST", route, spec, code=422)
    spec["job"]["items"]["b"] = 1
    api("POST", route, spec, role="reader", code=403)
    api("POST", route, spec, modules=("coverage",), code=403)
    api("POST", route, {**spec, "contract": {"job_id": "other"}}, code=422)
    assert api("GET", "jobs") == []
    job = api("POST", route, spec)["id"]
    assert api("GET", f"contracts/{job}/report")["certification"]["state"] == "not_started"
    api("POST", "contracts", {"job_id": job}, code=409)
    exhaustive = api("POST", route, {**spec, "contract": {}})["id"]
    assert not api("GET", f"contracts/{exhaustive}/report").get("certification")


def test_fixed_labels_atomic_batch_and_retry(api):
    job = statistical_job(api)
    order = api("POST", f"contracts/{job}/audit/start")["next_items"]
    a, b = order[:2]
    base = {"job_id": job, "event_id": "batch"}
    for pair in [[proof(a), proof(a, False)], [proof(a), proof(a) | {"sha256": "d" * 64}]]:
        api("POST", "events", base | {"data": {"items": pair}}, "observer", code=409)
    assert api("GET", f"contracts/{job}/audit")["checked"] == 0
    event = base | {"data": {"items": [proof(a)]}}
    assert not api("POST", "events", event, "observer")["duplicate"]
    assert api("POST", "events", event, "observer")["duplicate"]
    api(
        "POST",
        "events",
        base | {"event_id": "rollback", "data": {"items": [proof(b), proof(a, False)]}},
        "observer",
        code=409,
    )
    assert api("GET", f"contracts/{job}/audit")["checked"] == 1


def test_policy_is_validated_and_fixed_before_execution(api):
    weighted = api("POST", "jobs", {"items": {"a": 2, "b": 1}})["id"]
    stat = {"mode": "statistical", "risk_limit": RISK}
    api(
        "POST",
        "contracts",
        {"job_id": weighted, "minimum_coverage": "0.5", "certification": stat},
        code=422,
    )
    unit = api("POST", "jobs", {"items": {"a": 1, "b": 1}})["id"]
    api("POST", "contracts", {"job_id": unit, "certification": stat}, code=422)  # coverage 1
    api("POST", "contracts", {"job_id": unit, "certification": {"mode": "statistical"}}, code=422)
    api("POST", "contracts", {"job_id": unit, "certification": {"risk_limit": RISK}}, code=422)
    api(
        "POST",
        "contracts",
        {"job_id": unit, "minimum_coverage": "0.5", "certification": {**stat, "risk_limit": "0.5"}},
        code=422,
    )
    # Explicit exhaustive mode keeps the historical contract form.
    api("POST", "contracts", {"job_id": unit, "certification": {"mode": "exhaustive"}})
    assert "certification" not in api("GET", f"contracts/{unit}/report")
    api("POST", f"contracts/{unit}/audit/start", code=409)
    job = statistical_job(api)
    api("POST", "contracts", {"job_id": job, "minimum_coverage": "0.5"}, code=409)


@pytest.mark.parametrize("minimum,risk", [("0.95", RISK), ("0.95000000000", "0.050000000000")])
def test_certified_mission_and_v2_certificate(api, monkeypatch, minimum, risk):
    from backend.modules import certification as service

    job = statistical_job(api, minimum, risk)
    m0 = N - 190
    report = api("GET", f"contracts/{job}/report")
    assert report["certification"]["state"] == "not_started"
    assert "sample_audit_incomplete" in report["violations"]
    planned = api("GET", f"contracts/{job}/audit?unit_cost_micros=1000")["plan"]
    needed = planned["checks_if_defects_found"]["0"]
    assert needed == audit.checks_needed(N, m0, Fraction(RISK))[0]
    assert planned["exhaustive"] == {"guarantee": "exact", "checks": N, "cost_micros": N * 1000}
    status = api("POST", f"contracts/{job}/audit/start")
    api("POST", f"contracts/{job}/audit/start", code=409)
    claims = {"items": [{"item": "i000", "status": "success"}]}
    api("POST", "events", {"job_id": job, "event_id": "late", "data": claims}, "agent", code=409)
    order = audit.audit_order(sorted(f"i{n:03d}" for n in range(N)), bytes.fromhex(status["seed"]))
    assert status["next_items"] == order[:20]
    # Checking out of order does not count: the audit stops at the first unchecked item.
    observe(api, job, [order[1]], "skip")
    assert api("GET", f"contracts/{job}/audit")["checked"] == 0
    observe(api, job, order[: needed - 1], "first")
    state = api("GET", f"contracts/{job}/audit")
    assert (state["checked"], state["state"]) == (needed - 1, "continue")
    observe(api, job, order[needed - 1 : needed], "last")
    state = api("GET", f"contracts/{job}/audit")
    assert (state["state"], state["guarantee"], state["defects"]) == ("certified", "statistical", 0)
    report = api("GET", f"contracts/{job}/report")
    assert report["violations"] == ["critical_missing", "job_open"]
    observe(api, job, CRITICAL, "critical")
    api("POST", f"jobs/{job}/close")
    report = api("GET", f"contracts/{job}/report")
    assert (report["decision"], report["violations"]) == ("accept", [])
    cert = api("GET", f"jobs/{job}/certificate")
    assert cert["decision"] == "accept" and cert["checks"]["sample_audit"] is True
    assert "coverage" not in cert["checks"] and cert["certification"]["guarantee"] == "statistical"
    # The exact evidence stays visible: most items were never checked.
    assert cert["coverage"]["validated"] == needed + len(CRITICAL) < N

    private, record = issuer(api.org)
    monkeypatch.setattr(service, "signing_key", lambda: private)
    monkeypatch.setattr(service, "trust_registry", lambda: dsse.Registry(keys=[record]))
    signed = api("POST", f"jobs/{job}/certificate/export")
    assert signed["payloadType"] == dsse.MEDIA_V2
    claims = json.loads(b64decode(signed["payload"]))
    assert (
        claims["schema_version"] == dsse.SCHEMA_V2 and claims["guarantee"]["state"] == "certified"
    )
    assert claims["guarantee"]["risk_limit"] == RISK and "certification" not in claims["rules"]
    assert api("POST", f"jobs/{job}/certificate/verify", signed)["current_validity"] == "current"
    registry = dsse.Registry(keys=[record])
    verified = dsse.verify(signed, registry, organization=api.org, job_id=job, scope=None)
    assert verified["claims"]["guarantee"]["checked"] == str(needed)
    # A v1 verifier view of the same bytes fails: the media type is signed.
    with pytest.raises(ValueError):
        dsse.verify(
            {**signed, "payloadType": dsse.MEDIA},
            registry,
            organization=api.org,
            job_id=job,
            scope=None,
        )
    # A statistical claim can never be relabelled as exhaustive coverage, even by its signer.
    forged = {**claims, "checks": {**claims["checks"], "coverage": True}}
    with pytest.raises(ValueError):
        dsse.check_semantics(forged)
    v1 = {k: v for k, v in claims.items() if k != "guarantee"}
    with pytest.raises(ValueError):
        dsse.check_semantics(v1)
    tampered = {
        **signed,
        "payload": b64encode(json.dumps({**claims, "decision": "reject"}).encode()).decode(),
    }
    with pytest.raises(ValueError):
        dsse.verify(tampered, registry, organization=api.org, job_id=job, scope=None)


def test_refuted_and_incomplete_audits_reject_at_closure(api):
    job = statistical_job(api, minimum="0.99")  # m0 = 2
    order = api("POST", f"contracts/{job}/audit/start")["next_items"]
    observe(api, job, order[:3], "bad", ok=False)
    state = api("GET", f"contracts/{job}/audit")
    assert (state["state"], state["guarantee"], state["defects"]) == ("refuted", "exact", 3)
    observe(api, job, CRITICAL, "critical")
    api("POST", f"jobs/{job}/close")
    report = api("GET", f"contracts/{job}/report")
    assert report["decision"] == "reject" and "sample_audit_refuted" in report["violations"]

    open_job = statistical_job(api)
    observe(api, open_job, CRITICAL, "critical")
    api("POST", f"jobs/{open_job}/close")
    report = api("GET", f"contracts/{open_job}/report")
    assert report["decision"] == "reject" and report["certification"]["state"] == "not_started"
    assert api("GET", f"jobs/{open_job}/certificate")["checks"]["sample_audit"] is False
