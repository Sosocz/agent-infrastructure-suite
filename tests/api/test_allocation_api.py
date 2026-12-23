from uuid import uuid4


def test_saved_allocation_replay_and_scope(api):
    spec = {
        "request_id": "allocation",
        "unit": "units",
        "budget": 4,
        "strata": {
            "a": {"weight": 4, "current": 1, "maximum": 5, "unit_cost": 3},
            "b": {"weight": 12, "current": 5, "maximum": 10, "unit_cost": 2},
        },
    }
    opts = {"modules": ("audit",)}
    saved = api("POST", "audit/allocation", spec, **opts)
    result = saved["result"]
    assert result["allocation"]["b"]["additional"] == 2
    assert result["status"] == "optimal" and not result["can_execute"]
    path = "audit/allocation/" + saved["id"]
    assert api("GET", path, **opts) == saved
    assert api("POST", "audit/allocation", spec, **opts) == saved
    api("GET", path, role="reader", code=403, **opts)
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    api("GET", "audit/drift/" + saved["id"], code=404, **opts)
    api("POST", "audit/allocation", spec | {"budget": 0}, code=409, **opts)
    api("POST", "audit/allocation", spec, role="observer", code=403, **opts)
    api("POST", "audit/allocation", spec, modules=("independence",), code=403)
