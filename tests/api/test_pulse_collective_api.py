from uuid import uuid4


def test_collective_advice_remains_separate_from_verified_pulse(api):
    spec = {
        "request_id": "panel",
        "classes": ["yes", "no"],
        "answers": {
            "a": {"one": "yes", "two": "yes"},
            "b": {"one": "no", "two": "no"},
            "c": {"one": "yes", "two": "no"},
        },
    }
    opts = {"modules": ("audit",)}
    saved = api("POST", "audit/collective-advice", spec, **opts)
    result = saved["result"]
    assert result["symmetric_error_diagnostic"] is None
    assert not (result["counts_as_verified"] or result["can_execute"])
    assert set(result["reliability"]) == {"one", "two"}
    assert api("POST", "audit/collective-advice", spec, **opts) == saved
    path = "audit/collective-advice/" + saved["id"]
    assert api("GET", path, **opts) == saved
    api("GET", path, role="reader", code=403, **opts)
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    api("GET", "audit/prediction/" + saved["id"], code=404, **opts)
    api(
        "POST",
        "audit/collective-advice",
        spec | {"diagnostic": "symmetric_errors"},
        code=409,
        **opts,
    )
    opt_in = api(
        "POST",
        "audit/collective-advice",
        spec | {"request_id": "diagnostic", "diagnostic": "symmetric_errors"},
        **opts,
    )["result"]["symmetric_error_diagnostic"]
    assert opt_in["interpretation"] == "heuristic_model_deviation_only"
    assert opt_in["false_positive_rate_controlled"] is False
    assert not opt_in["per_agent"]  # Two agents cannot form a triplet.


def test_collective_label_and_cardinality_validation(api):
    spec = {"request_id": "bad", "classes": ["y", "n"], "answers": {"q": {"a": "y", "b": "n"}}}
    opts = {"modules": ("audit",)}
    for update in (
        {"classes": ["y", "y"]},
        {"answers": {"q": {"a": "y", "b": "unknown"}}},
        {"answers": {"q": {"a": "y"}}},
        {"answers": {str(n): {f"agent-{n}": "y"} for n in range(17)}},
        {"iterations": 101},
    ):
        api("POST", "audit/collective-advice", spec | update, code=422, **opts)
