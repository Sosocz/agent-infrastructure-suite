"""Audit, Recheck and Pulse through PostgreSQL, SDK and MCP."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from ais_client import APIError, Client
from ais_client.mcp import call_tool, describe
from fastapi.testclient import TestClient

from tests.api.test_sdk_products import Bridge


def test_recheck_keeps_legacy_openapi_references(db):
    import json
    from pathlib import Path

    from backend.main import app

    schema = app.openapi()
    assert schema == json.loads((Path(__file__).parents[2] / "schemas/openapi.json").read_bytes())
    models = schema["components"]["schemas"]
    assert {"RecheckFact", "RecheckClaim", "Fact", "Claim"} <= models.keys()
    sync = schema["paths"]["/v1/sync"]["post"]["requestBody"]["content"]["application/json"]
    assert sync["schema"]["discriminator"]["mapping"]["claim_task"] == "#/components/schemas/Claim"
    observe = schema["paths"]["/v1/verify/runtime/{job}/observe"]["post"]
    body = observe["requestBody"]["content"]["application/json"]
    assert body["schema"]["$ref"] == "#/components/schemas/Fact"


@pytest.fixture
def clients(db):
    from backend.core import issue
    from backend.main import app

    org = uuid4().hex
    with TestClient(app) as transport:

        def make(role, tenant=org):
            kid, key = issue(tenant, role, ["audit"])
            return kid, Client("http://127.0.0.1", key, transport=Bridge(transport))

        observer, verifier = make("observer")
        _, manager = make("manager")
        _, outsider = make("manager", uuid4().hex)
        _, wrong = make("observer")
        spec = {
            "request_id": "run",
            "model_revision": "m1",
            "capability": "solve",
            "protocol_sha256": "a" * 64,
            "observer": observer,
            "target_ppm": 800000,
            "ttl_seconds": 120,
            "items": {"a": 10, "b": None},
        }
        with manager, verifier, wrong, outsider:
            yield manager, verifier, wrong, outsider, spec


def event(name="first", outcome="success", prev=0, sha="a"):
    return {
        "item": "a",
        "event_id": name,
        "previous_revision": prev,
        "outcome": outcome,
        "evidence_sha256": sha * 64,
    }


def reject(status, fn, *args):
    with pytest.raises(APIError) as err:
        fn(*args)
    assert err.value.status == status


def tool(c, name, args):
    out = call_tool(c, "ais_audit_" + name, args)
    assert not out["isError"], out
    return out["structuredContent"]


def test_measurement_contract(clients):
    m, v, wrong, other, spec = clients
    write = "ais_audit_pulse_record_verified_outcome"
    assert write in {x["name"] for x in describe(v)}
    assert write not in {x["name"] for x in describe(m)}
    receipt = tool(m, "pulse_register_session", spec)
    sid = receipt["id"]
    assert receipt == m.pulse.register_session(spec)
    reject(409, m.pulse.register_session, spec | {"target_ppm": 1})
    reject(422, m.pulse.register_session, spec | {"items": {"a": True}})
    reject(403, wrong.pulse.record_verified_outcome, sid, event())
    reject(403, m.pulse.record_verified_outcome, sid, event())
    reject(403, v.pulse.capability_status, sid)
    reject(404, other.pulse.capability_status, sid)
    reject(422, v.pulse.record_verified_outcome, sid, event() | {"item": "z"})
    params = {"session_id": sid}
    first = tool(v, "pulse_record_verified_outcome", params | {"event": event()})
    assert first["revision"] == first["seq"] == 1
    reject(409, v.pulse.record_verified_outcome, sid, event("repeat", prev=1))
    reject(409, v.pulse.record_verified_outcome, sid, event("first", "failure"))
    reject(409, v.pulse.record_verified_outcome, sid, event("late", "failure"))
    v.pulse.record_verified_outcome(sid, event("correction", "failure", 1, "b"))
    assert first == v.pulse.record_verified_outcome(sid, event())
    status = tool(m, "pulse_capability_status", params)
    assert status["cohort_target"] == "missed" and not status["can_execute"]
    hist = tool(m, "pulse_capability_history", params | {"after": 1})
    assert [e["outcome"] for e in hist["events"]] == ["failure"]
    assert not hist["has_more"]
    second = m.pulse.register_session(spec | {"request_id": "new", "model_revision": "m2"})["id"]
    result = tool(m, "pulse_compare_sessions", {"baseline": sid, "candidate": second})
    assert result["cohort_change"] == "indeterminate"
    reject(404, other.pulse.compare_sessions, sid, second)
    third = m.pulse.register_session(spec | {"request_id": "diff", "capability": "other"})["id"]
    reject(422, m.pulse.compare_sessions, sid, third)


def test_concurrent_revisions(clients):
    m, v, _, _, spec = clients
    sid = m.pulse.register_session(spec)["id"]

    def append(letter):
        try:
            return v.pulse.record_verified_outcome(sid, event(letter, sha=letter))["revision"]
        except APIError as exc:
            return exc.status

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(append, ["d", "e"])) == [1, 409]
    assert len(m.pulse.capability_history(sid)["events"]) == 1


def test_recheck_api(clients):
    m, v, _, _, _ = clients
    spec = {
        "facts": {
            "stock": {
                "observed_at": "2020-01-01T00:00:00Z",
                "version": "v1",
                "ttl_seconds": 60,
                "present": True,
            }
        },
        "claims": {"buy": {"supports": [["stock"]]}},
    }
    result = tool(m, "recheck", spec)
    assert result["claims"]["buy"] == "recheck" and not result["can_execute"]
    reject(403, v.recheck, spec)
    reject(422, m.recheck, spec | {"claims": {"buy": {"supports": [["buy"]]}}})
