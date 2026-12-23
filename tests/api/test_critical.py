def test_critical_overrides_threshold_and_does_not_leak(api):
    manifest = {"items": {"a": 99, "b": 1}, "critical": ["b"]}
    for bad in [["b", "b"], ["c"], None]:
        api("POST", "jobs", manifest | {"critical": bad}, code=422)
    job = api("POST", "jobs", manifest)["id"]
    api("POST", "contracts", {"job_id": job, "minimum_coverage": "0.9"})
    assert api("GET", f"contracts/{job}/report")["decision"] == "unknown"
    event = {
        "job_id": job,
        "event_id": "obs",
        "data": {
            "items": [
                {"item": "a", "status": "success", "sha256": "e" * 64},
                {"item": "b", "status": "failed"},
            ]
        },
    }
    api("POST", "events", event, role="observer")
    api(
        "POST",
        "events",
        {**event, "data": {"items": [{"item": "b", "status": "success"}]}},
        role="agent",
    )
    result = api("POST", f"jobs/{job}/close")
    assert result["weighted_ratio"] == 0.99
    assert result["overclaimed"] == 1 and result["critical_missing_count"] == 1
    assert result["contract"]["violations"] == ["critical_missing"]
    assert result["contract"]["decision"] == "reject" and not result["contract"]["valid"]
    assert "overclaimed_items" not in api("GET", "jobs")[0]
    detail = f"coverage/jobs/{job}/discrepancies"
    assert api("GET", detail) == {
        "critical_missing": ["b"],
        "overclaimed_items": ["b"],
        "failed_items": ["b"],
    }
    api("GET", detail, modules=("economics",), code=403)
    assert api("GET", f"jobs/{job}/replay")["matches"]


def test_cost_per_obligation_is_exact_and_scoped(api):
    job = api("POST", "jobs", {"items": {"a": 1, "b": 1}})["id"]
    path = f"economics/jobs/{job}"
    field = "micros_per_validated_item"
    assert api("GET", path)[field] is None
    data = {
        "items": [{"item": x, "status": "success", "sha256": "b" * 64} for x in ("a", "b")],
        "charges": [
            {
                "category": "tool",
                "attempt": "one",
                "charge_id": "usage",
                "basis": "billed",
                "amount_micros": 3,
                "outcome": "success",
            }
        ],
    }
    api("POST", "events", {"job_id": job, "event_id": "obs", "data": data}, role="observer")
    assert api("GET", path)[field] == {"num": "3", "den": "2"}
    assert field not in api("GET", path, modules=("economics",))
