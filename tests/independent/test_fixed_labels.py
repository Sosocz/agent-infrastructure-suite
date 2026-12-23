"""Check the frozen-population assumption at the HTTP boundary."""

from fastapi.testclient import TestClient


def test_observed_failures_cannot_be_erased_after_the_draw(api):
    from backend.core import issue
    from backend.main import app

    job = api("POST", "jobs", {"items": {"a": 1, "b": 1, "c": 1}})["id"]
    api(
        "POST",
        "contracts",
        {
            "job_id": job,
            "minimum_coverage": "0.5",
            "certification": {"mode": "statistical", "risk_limit": "0.05"},
        },
    )
    draw = api("POST", f"contracts/{job}/audit/start")["next_items"]
    bad = [{"item": k, "status": "failed"} for k in draw[:2]]
    api(
        "POST",
        "events",
        {"job_id": job, "event_id": "defects", "data": {"items": bad}},
        role="observer",
    )
    assert api("GET", f"contracts/{job}/audit")["state"] == "refuted"
    fixes = [{"item": k, "status": "success", "sha256": "b" * 64} for k in draw[:2]]
    with TestClient(app) as client:
        key = issue(api.org, "observer")[1]
        response = client.post(
            "/v1/events",
            headers={"X-API-Key": key},
            json={"job_id": job, "event_id": "repair", "data": {"items": fixes}},
        )
    assert response.status_code == 409
    assert response.json()["detail"] == "audit_label_fixed"
    after = api("GET", f"contracts/{job}/audit")
    assert (after["state"], after["defects"]) == ("refuted", 2)
    api("POST", f"jobs/{job}/close")
    assert api("GET", f"jobs/{job}/certificate")["decision"] == "reject"
