from datetime import UTC, datetime, timedelta

import pytest


def test_event_key_is_local_to_a_job(api):
    for name in ("a", "b"):
        job = api("POST", "jobs", {"items": {name: 1}})["id"]
        payload = {
            "job_id": job,
            "event_id": "batch-001",
            "data": {"items": [{"item": name, "status": "failed"}]},
        }
        assert not api("POST", "events", payload, role="observer")["duplicate"]
        assert api("POST", "events", payload, role="observer")["duplicate"]
        api("POST", "events", payload | {"agent_id": "other"}, role="observer", code=409)


@pytest.mark.parametrize(
    ("change", "valid"),
    [
        ({}, True),
        ({"status": "failed"}, True),
        ({"status": "skipped"}, True),
        ({"sha256": "a" * 64}, False),
        ({"format": "pdf"}, False),
    ],
)
def test_review_changes_only_on_new_evidence(api, change, valid):
    job = api("POST", "jobs", {"items": {"one": 1}})["id"]
    api("POST", "contracts", {"job_id": job, "human_review": True})
    item = {"item": "one", "status": "success", "format": "json", "sha256": "b" * 64}

    def send(eid, row):
        api(
            "POST",
            "events",
            {"job_id": job, "event_id": eid, "data": {"items": [row]}},
            role="observer",
        )

    send("first", item)
    api(
        "POST",
        "events",
        {"job_id": job, "event_id": "review", "data": {"review": True}},
        role="reviewer",
    )
    send("second", item | change)
    assert api("POST", f"jobs/{job}/close")["contract"]["valid"] is valid
    assert api("GET", f"jobs/{job}/replay")["matches"]


def test_deadline_and_settled_cost_reject_without_closure(api):
    from backend.missions import evaluate

    now = datetime.now(UTC)

    class Clock:
        def sql(self, _):
            return self

        def scalar_one(self):
            return now

    job = {
        "id": "job",
        "created_at": now - timedelta(seconds=2),
        "body": {"critical": [], "contract": {"minimum_coverage": "1", "deadline_seconds": 1}},
    }
    facts = {
        "coverage": {"done_weight": 95, "total_weight": 100, "formats": []},
        "costs": {"total_micros": 1, "settled": True},
        "reviewed": False,
    }
    assert evaluate(Clock(), job, facts)["decision"] == "reject"
    job["body"]["contract"]["deadline_seconds"] = 3
    assert evaluate(Clock(), job, facts)["decision"] == "unknown"
    job["body"]["contract"]["maximum_cost_micros"] = 0
    assert evaluate(Clock(), job, facts)["decision"] == "reject"
    facts["costs"]["settled"] = False
    assert evaluate(Clock(), job, facts)["decision"] == "unknown"


def test_unit_cost_aggregates_only_closed_settled_jobs(api):
    field = "micros_per_validated_item"
    for i, amount in enumerate([3, 4, 50, 100]):
        job = api("POST", "jobs", {"items": {"a": 1, "b": 1}})["id"]
        data = {
            "items": [{"item": x, "status": "success", "sha256": "b" * 64} for x in ("a", "b")],
            "charges": [
                {
                    "category": "tool",
                    "attempt": "one",
                    "charge_id": "usage",
                    "basis": "estimated" if i == 2 else "billed",
                    "amount_micros": amount,
                    "outcome": "success",
                }
            ],
        }
        api("POST", "events", {"job_id": job, "event_id": job, "data": data}, role="observer")
        if i != 3:
            api("POST", f"jobs/{job}/close")
    assert api("GET", "economics/compare")[field] == {"num": "7", "den": "4"}
    assert field not in api("GET", "economics/compare", modules=("economics",))
