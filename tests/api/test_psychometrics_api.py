from uuid import uuid4


def test_adaptive_test_saved_under_audit_permissions(api):
    spec = {
        "request_id": "psychometric",
        "unit": "units",
        "budget": 1,
        "horizon": 1,
        "prior": [{"ability_milli": -1000, "weight": 1}, {"ability_milli": 1000, "weight": 1}],
        "items": {"q": {"kind": "2pl", "difficulty_milli": 0, "cost": 1}},
    }
    opts = {"modules": ("audit",)}
    saved = api("POST", "audit/adaptive-test", spec, **opts)
    assert saved["result"]["policy"]["item"] == "q"
    assert saved["result"]["status"] == "optimal" and not saved["result"]["can_execute"]
    path = "audit/adaptive-test/" + saved["id"]
    assert api("GET", path, **opts) == saved
    assert api("POST", "audit/adaptive-test", spec, **opts) == saved
    api("GET", path, role="reader", code=403, **opts)
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    api("GET", "audit/prediction/" + saved["id"], code=404, **opts)
    api("POST", "audit/adaptive-test", spec | {"budget": 0}, code=409, **opts)
    api("POST", "audit/adaptive-test", spec, role="observer", code=403, **opts)
    api("POST", "audit/adaptive-test", spec, modules=("independence",), code=403)
