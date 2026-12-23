"""SDK methods that no other test runs against the real API and PostgreSQL."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from ais_client import AccountClient, Client

from tests.api.test_mcp_every_tool import MODULES, A, B, C, team  # noqa: F401
from tests.api.test_sdk_products import URL, transport  # noqa: F401


def test_missions_and_certificates(team):  # noqa: F811
    manager, observer = team.clients["manager"], team.clients["observer"]
    job = manager.create_job({"a": 1, "b": 1})["id"]
    manager.create_contract(job, minimum_coverage="1")
    for n, item in enumerate(("a", "b")):
        data = {"items": [{"item": item, "status": "success", "sha256": A}]}
        if n:
            assert manager.inspection_plan(job, {"b": 5}, available_micros=10)
            assert manager.validate(job)["valid"] is False
            assert manager.violations(job)["violations"]
        observer.record({"job_id": job, "event_id": item, "data": data})
    charge = {
        "charge_id": "1",
        "amount_micros": 9,
        "category": "model",
        "basis": "billed",
        "attempt": "1",
        "model": "m",
        "outcome": "success",
    }
    observer.record({"job_id": job, "event_id": "bill", "data": {"charges": [charge]}})
    manager.close_job(job)
    assert any(row["id"] == job for row in manager.list_jobs(limit=5))
    signed = manager.export_certificate(job)
    assert manager.verify_certificate(job, signed)["signature_valid"]
    manager.revoke_certificate(job, "test")
    assert manager.verify_certificate(job, signed)["current_validity"] != "current"
    assert manager.compare() is not None
    assert manager.forecast(jobs=2) is not None


def test_reservation_release(team):  # noqa: F811
    agent = team.clients["agent"]
    members = [team.ids["agent"]]
    made = team("manager", "ais_sync_create_workspace", request_id="w", members=members)
    workspace = made["workspace"]
    held = agent.sync(
        "reserve", workspace=workspace, request_id="r", resources=["x"], lease_seconds=60
    )
    epochs = {row["resource"]: row["epoch"] for row in held["held"]}
    released = agent.sync_release(workspace, request_id="f", epochs=epochs)
    assert released["released"] == ["x"]


def test_reference_products(team):  # noqa: F811
    manager, observer = team.clients["manager"], team.clients["observer"]
    manager.failures.set_compatibility("m1", ["task"])
    cohort = {
        "method": "m1",
        "task": "t",
        "model_version": "v",
        "tools_version": "v",
        "environment": "e",
        "protocol": "p",
        "period": "2026-12",
        "success_rule": "s",
    }
    seen = observer.failures.observe_attempt(cohort, "one", True)
    assert manager.failures.cohort(seen["cohort_id"])
    data = manager.datasets.register(b"rows", source="s", license="MIT", personal_data=False)
    assert manager.datasets.passport(data["id"])
    spec = {"hypothesis": "h", "code_sha256": A, "image_sha256": B, "dataset_sha256": C}
    run = manager.experiments.create({**spec, "model": "m", "seed": 1})["id"]
    for series in ("reference", "observed"):
        manager.experiments.add_metrics(run, series=series, values=[1, 2])
    assert manager.experiments.manifest(run) and manager.experiments.compare(run)
    fact = manager.knowledge.create(source="s", version="1", ttl_seconds=3600)["id"]
    before = datetime.now(UTC) + timedelta(seconds=1)
    manager.knowledge.refresh(fact, version="2")
    assert len(manager.knowledge.history(fact)) == 2
    assert manager.knowledge.expired() is not None
    assert manager.knowledge.as_of(
        fact, as_known_at=before.isoformat(), valid_at=datetime.now(UTC).isoformat()
    )


def test_account_plane(transport, monkeypatch, tmp_path):  # noqa: F811
    prices = Path("apps/dashboard/local/billing.json")
    monkeypatch.setenv("AIS_PAYMENT_MODE", "local_test")
    monkeypatch.setenv("AIS_TEST_BILLING_FILE", str(prices.resolve()))
    with AccountClient(URL, transport=transport) as owner:
        out = owner.signup(f"{uuid4().hex}@example.test", "test account password", "First")
        owner.verify_email(out["email_verification"]["token"])
        org = owner.create_organization("Second")["id"]
        assert org != out["organization"]["id"]
        assert owner.organization(org)["id"] == org
        assert owner.plans() and owner.billing_preview(org)
        key = owner.create_api_key(org, name="k", role="reader", modules=["knowledge"])
        assert [row["id"] for row in owner.api_keys(org)] == [key["id"]]
        assert key["key"] not in json.dumps(owner.api_keys(org))
        catalog = owner._call("GET", f"orgs/{org}/billing/test-catalog")
        assert catalog["mode"] == "local_test"
        with Client(URL, key["key"], transport=transport) as reader:
            assert reader.capabilities()["organization"] == org
