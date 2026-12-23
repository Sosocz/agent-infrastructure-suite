from uuid import uuid4

from ais_client import Client

from tests.api.test_sdk_products import URL, transport  # noqa:F401


def test_drift_replay_scope_and_unknown_observations(api):
    opts = {"modules": ("audit",)}
    request = {
        "request_id": "drift",
        "target_ppm": 750000,
        "risk_ppm": 50000,
        "observations": [{"unit": str(i), "outcome": False} for i in range(12)],
    }
    saved = api("POST", "audit/drift", request, **opts)
    assert saved["result"]["alert"]
    assert api("POST", "audit/drift", request, **opts) == saved
    assert api("GET", "audit/drift/" + saved["id"], **opts) == saved
    api("GET", "audit/drift/" + saved["id"], tenant=uuid4().hex, code=404, **opts)
    api("POST", "audit/drift", request, role="observer", code=403, **opts)
    api("POST", "audit/drift", request, modules=("independence",), code=403)
    api("POST", "audit/drift", request | {"risk_ppm": 100000}, code=409, **opts)
    missing = api(
        "POST",
        "audit/drift",
        request
        | {
            "request_id": "missing",
            "observations": [{"unit": "x", "outcome": None}],
        },
        **opts,
    )
    assert not missing["result"]["alert"] and missing["result"]["counted"] == 0


def test_drift_sdk(db, transport):  # noqa:F811
    from backend.core import issue

    _, key = issue(uuid4().hex, "manager", ["audit"])
    with Client(URL, key, transport=transport) as client:
        saved = client.assess_drift(
            {
                "request_id": "sdk",
                "target_ppm": 500000,
                "risk_ppm": 50000,
                "observations": [{"unit": "one", "outcome": None}],
            }
        )
        assert client.drift_result(saved["id"]) == saved
        assert saved["result"]["e_value"] == "1"
