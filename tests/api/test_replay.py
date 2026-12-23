from concurrent.futures import ThreadPoolExecutor


def new_job(api):
    job = api("POST", "jobs", {"name": "Réception", "items": {"a": 1, "b": 2}})["id"]
    api("POST", "contracts", {"job_id": job, "minimum_coverage": "0.66"})
    event = {
        "job_id": job,
        "event_id": "obs-" + job,
        "data": {"items": [{"item": "b", "sha256": "e" * 64, "status": "success"}]},
    }
    return job, event


def test_replay_is_stable_across_retries_and_late_evidence(api):
    job, event = new_job(api)
    path = f"jobs/{job}"
    api("GET", path + "/replay", code=409)
    api("POST", "events", event, role="agent")
    api("POST", "events", event, role="observer")
    result = api("POST", path + "/close")
    assert result["contract"]["valid"] and result["validated"] == 1
    replay = api("GET", path + "/replay")
    assert replay["matches"] and replay["event_count"] == 2
    assert replay["snapshot_matches"] and replay["decision_matches"] and replay["digest_matches"]
    assert replay["rules_version"] and len(replay["digest"]) == 64
    assert api("POST", "events", event, role="observer")["duplicate"]
    api("POST", "events", event | {"event_id": "late"}, role="observer", code=409)
    assert api("GET", path + "/replay") == replay
    api("GET", path + "/replay", role="reader", code=403)
    api("GET", path + "/replay", modules=("coverage",), code=403)
    api("GET", path + "/replay", tenant="different_" + job, code=404)


def test_close_and_record_are_serializable(api):
    job, event = new_job(api)

    def record():
        # Either outcome is legal. The persisted state must agree with the response.
        from fastapi.testclient import TestClient

        from backend.core import issue
        from backend.main import app

        key = issue(api.org, "observer")[1]
        with TestClient(app) as c:
            return c.post("/v1/events", json=event, headers={"X-API-Key": key}).status_code

    with ThreadPoolExecutor(2) as pool:
        outcome = pool.submit(record)
        closed = api("POST", f"jobs/{job}/close")
    status = outcome.result()
    assert status in (200, 409)
    assert closed["validated"] == int(status == 200)
    assert api("GET", f"jobs/{job}/replay")["matches"]


def test_replay_detects_different_rule_output_without_rewriting_history(api, monkeypatch):
    from backend import missions

    job, event = new_job(api)
    api("POST", "events", event, role="observer")
    api("POST", f"jobs/{job}/close")
    monkeypatch.setattr(missions, "verdict", lambda *a, **kw: ["forced_difference"])
    assert api("GET", f"contracts/{job}/report")["valid"]
    assert not api("GET", f"jobs/{job}/replay")["matches"]
