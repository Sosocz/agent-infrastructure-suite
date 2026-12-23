from uuid import uuid4


def test_prediction_saved_advisory_and_scoped(api):
    spec = {
        "request_id": "forecast",
        "features": ["kind"],
        "history": [
            {"unit": "a", "signals": {"kind": "x"}, "failed": True},
            {"unit": "b", "signals": {"kind": "x"}, "failed": None},
        ],
        "queries": [{"unit": "c", "signals": {"kind": "x"}}],
    }
    opts = {"modules": ("audit",)}
    saved = api("POST", "audit/prediction", spec, **opts)
    result = saved["result"]
    assert [r["failure_ppm"] for r in result["forecasts"]] == [500000, 750000, 750000]
    assert result["scored"] == 1 and result["missing"] == 1 and not result["can_execute"]
    path = "audit/prediction/" + saved["id"]
    assert api("GET", path, **opts) == saved
    assert api("POST", "audit/prediction", spec, **opts) == saved
    api("GET", path, role="reader", code=403, **opts)
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    api("GET", "audit/allocation/" + saved["id"], code=404, **opts)
    api("POST", "audit/prediction", spec | {"window_size": None}, code=409, **opts)
    api("POST", "audit/prediction", spec, role="observer", code=403, **opts)
    api("POST", "audit/prediction", spec, modules=("independence",), code=403)
