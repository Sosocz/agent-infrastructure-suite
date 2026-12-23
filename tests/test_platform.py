from uuid import uuid4

import pytest
from test_trust import charge, create, event


def test_human_review_survives_invoice_but_not_new_work(api):
    for changed in [False, True]:
        job = create(api)
        api("POST", "contracts", {"job_id": job, "human_review": True})
        api("POST", "events", event(job, eid=job), role="observer")
        api(
            "POST",
            "events",
            {"job_id": job, "event_id": job, "data": {"review": True}},
            role="reviewer",
        )
        api("POST", "events", charge(job) | {"event_id": "bill" + job}, role="observer")
        if changed:
            revised = event(job, eid="change" + job)
            revised["data"]["items"][0]["sha256"] = "a" * 64
            api("POST", "events", revised, role="observer")
        api("POST", f"jobs/{job}/close")
        assert api("GET", f"contracts/{job}/report")["valid"] is not changed


def test_no_implicit_fx_conversion(api):
    job = create(api)
    batch = charge(job)
    batch["data"]["charges"][0]["currency"] = "USD"
    api("POST", "events", batch, role="observer", code=422)
    batch["data"]["charges"][0]["currency"] = "EUR"
    api("POST", "events", batch, role="observer")
    assert api("GET", f"economics/jobs/{job}")["currency"] == "EUR"


def test_openapi_has_structured_success_responses(db):
    from backend.main import app

    for path, methods in app.openapi()["paths"].items():
        for endpoint in methods.values():
            assert endpoint["responses"]["200"]["content"]["application/json"]["schema"], path


def test_duplicate_manifest_keys_refused(api):
    from fastapi.testclient import TestClient

    from backend.core import issue
    from backend.main import app

    with TestClient(app) as c:
        key = issue(api.org, "manager")[1]
        response = c.post(
            "/v1/jobs",
            content='{"items":{"doc":1,"doc":2}}',
            headers={"X-API-Key": key, "Content-Type": "application/json"},
        )
        assert response.status_code == 422


def test_observation_is_shared_and_reconciled(api):
    job = create(api)
    c = api("POST", "contracts", {"job_id": job, "maximum_cost_micros": 34200000})["id"]
    batch = event(job)
    lines = charge(job)["data"]["charges"]
    batch["data"]["charges"] = [lines[0] | {"basis": "estimated", "amount_micros": 100}]
    api("POST", "events", batch, role="observer")
    assert api("GET", f"economics/jobs/{job}")["estimated_micros"] == 100
    api("POST", "economics/events", charge(job), role="observer")
    api("POST", f"jobs/{job}/close")
    assert api("GET", f"contracts/{c}/report")["valid"]
    result = api("GET", "economics/compare")
    assert result["validated_jobs"] == 1 and result["cost_per_validated_job_micros"] == 34200000


def test_reader_does_not_get_other_products(api):
    job = create(api)
    api("POST", "contracts", {"job_id": job})
    api("POST", "events", charge(job), role="observer")
    row = api("GET", "jobs", role="reader", modules=("coverage",))[0]
    assert "costs" not in row and "contract" not in row
    api("POST", "jobs", {"items": {"a": 1}}, role="reader", code=403)
    api("POST", "events", charge(job), role="observer", modules=("coverage",), code=403)


def test_cannot_close_mission_with_another_product_key(api):
    job = create(api)
    api("POST", "contracts", {"job_id": job})
    api("POST", f"jobs/{job}/close", modules=("economics",), code=403)
    assert api("GET", f"coverage/jobs/{job}")["status"] == "open"


def test_another_org_cannot_post_or_discover_cost(api):
    job = create(api)
    tenant = uuid4().hex
    api("POST", "events", event(job), role="observer", tenant=tenant, code=404)
    assert api("GET", "jobs", tenant=tenant) == []
    api("GET", f"economics/jobs/{job}", tenant=tenant, code=404)


def test_trace_contains_only_safe_metadata(api, db):
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from backend.main import provider

    dest = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(dest))
    api("POST", "jobs", {"items": {"secret-doc": 2}, "name": "sensitive-title"})
    span = dest.get_finished_spans()[-1]
    assert span.attributes["http.response.status_code"] == 200
    assert span.attributes["http.route"] == "/v1/jobs"
    assert not any(s in str(span.to_json()) for s in ("ais_", "secret-doc", "sensitive-title"))


def test_http_duration_metrics_use_bounded_safe_dimensions(api, monkeypatch):
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader

    from backend import main

    reader = InMemoryMetricReader()
    provider = MeterProvider(metric_readers=[reader])
    try:
        histogram = provider.get_meter("test").create_histogram(
            "http.server.request.duration", unit="s"
        )
        monkeypatch.setattr(main, "request_duration", histogram)
        api("GET", "jobs/secret-doc-not-a-real-job", code=404)
        api("GET", "jobs")
        data = reader.get_metrics_data()
        points = [
            point
            for resource in data.resource_metrics
            for scope in resource.scope_metrics
            for metric in scope.metrics
            for point in metric.data.data_points
        ]
        assert sum(point.count for point in points) == 2
        assert {point.attributes["http.response.status_code"] for point in points} == {200, 404}
        assert all(
            set(point.attributes)
            <= {"http.request.method", "http.response.status_code", "http.route"}
            for point in points
        )
        assert "secret-doc-not-a-real-job" not in data.to_json()
        assert all(point.sum >= 0 for point in points)
    finally:
        provider.shutdown()


def test_checked_in_schemas_follow_routes(db):
    import json
    from pathlib import Path

    from backend.main import app
    from backend.schemas import Event

    for name, value in [("event-v1", Event.model_json_schema()), ("openapi", app.openapi())]:
        path = Path(f"schemas/{name}.json")
        assert path.exists() and json.loads(path.read_text(encoding="utf-8")) == value


@pytest.mark.parametrize("role", ["reader", "agent", "observer", "reviewer"])
def test_keys_can_be_provisioned_via_cli(db, role):
    from fastapi.testclient import TestClient

    from backend import admin
    from backend.main import app

    creds = admin.run(["issue", uuid4().hex, role, "coverage"])
    with TestClient(app) as c:
        headers = {"X-API-Key": creds["key"]}
        response = c.get("/v1/jobs", headers=headers)
        assert response.status_code == (200 if role == "reader" else 403)
        assert admin.run(["revoke", creds["id"]])["revoked"]
        response = c.get("/v1/jobs", headers=headers)
        assert response.status_code == 401


def test_meter_reconciliation_on_replay_and_refusal(api, db):
    from backend import billing
    from backend.core import Context

    payload = {"request_id": "repeated", "graph": {}, "origins": {"a": "origin"}, "evidence": ["a"]}
    for _ in range(2):
        api("POST", "independence/analyze", payload, modules=("independence",))
    api(
        "POST",
        "independence/analyze",
        payload | {"evidence": ["b"]},
        modules=("independence",),
        code=409,
    )
    with db.begin() as conn:
        ctx = Context(conn, api.org, "accounting", "manager", [])
        ctx.sql("SELECT set_config('suite.org',:org,true)")
        result = billing.reconcile(ctx, billing.period())
        assert result["differences"] == {}
        assert result["logged"] == {"independence": 1, "*": 1}


def test_readiness_distinguishes_database_failure(db, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.exc import OperationalError

    from backend.main import app

    def unavailable():
        raise OperationalError("readiness", {}, OSError())

    with TestClient(app) as client:
        assert client.get("/v1/ready").status_code == 200
        monkeypatch.setattr(db, "connect", unavailable)
        assert client.get("/v1/ready").status_code == 503
        assert client.get("/v1/health").status_code == 200


def test_readiness_refuses_previous_schema_revision(db):
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from backend import SCHEMA_REVISION
    from backend.main import app

    with db.begin() as conn:
        original = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert original == SCHEMA_REVISION
        conn.execute(text("UPDATE alembic_version SET version_num='0008'"))
    try:
        with TestClient(app) as client:
            assert client.get("/v1/ready").status_code == 503
            assert client.get("/v1/health").status_code == 200
    finally:
        with db.begin() as conn:
            conn.execute(
                text("UPDATE alembic_version SET version_num=:revision"), {"revision": original}
            )
