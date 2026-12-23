from uuid import uuid4

from tests.independent.test_counterfactual import confounded


def test_counterfactual_saved_receipt_scope_and_replay(api):
    spec = confounded(True).model_dump() | {"request_id": "counterfactual"}
    opts = {"modules": ("audit",)}
    saved = api("POST", "audit/counterfactual", spec, **opts)
    assert (
        saved["result"]["counterfactual"]["probability"] == "1"
        and not saved["result"]["can_execute"]
    )
    path = "audit/counterfactual/" + saved["id"]
    assert api("GET", path, **opts) == saved
    assert api("POST", "audit/counterfactual", spec, **opts) == saved
    api("GET", path, role="reader", code=403, **opts)
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    api("GET", "audit/prediction/" + saved["id"], code=404, **opts)
    api("POST", "audit/counterfactual", spec | {"intervention": {"x": "0"}}, code=409, **opts)
    api("POST", "audit/counterfactual", spec, role="observer", code=403, **opts)
    api("POST", "audit/counterfactual", spec, modules=("independence",), code=403)


def test_causal_bounds_saved_without_claiming_point_identification(api):
    spec = {"request_id": "bounds", "masses": {"x0_y0": 50, "x0_y1": 0, "x1_y0": 0, "x1_y1": 50}}
    opts = {"modules": ("audit",)}
    saved = api("POST", "audit/causal-bounds", spec, **opts)
    assert saved["result"]["average_treatment_effect"] == {
        "lower": "0",
        "upper": "1",
        "point_identified": False,
    }
    path = "audit/causal-bounds/" + saved["id"]
    assert api("GET", path, **opts) == saved
    assert api("POST", "audit/causal-bounds", spec, **opts) == saved
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    api("GET", "audit/counterfactual/" + saved["id"], code=404, **opts)
