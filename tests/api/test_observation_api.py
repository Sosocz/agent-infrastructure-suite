from uuid import uuid4

from ais_client import Client

from tests.api.test_sdk_products import URL, transport  # noqa:F401
from tests.independent.test_observation import example


def test_observation_plan_saved_scoped_and_replayed(api):
    spec = example() | {"request_id": "observation"}
    opts = {"modules": ("audit",)}
    saved = api("POST", "audit/observation-plan", spec, **opts)
    assert saved["result"]["net_information_value"] == "2"
    assert api("POST", "audit/observation-plan", spec, **opts) == saved
    assert api("GET", "audit/observation-plan/" + saved["id"], **opts) == saved
    api("GET", "audit/observation-plan/" + saved["id"], role="reader", code=403, **opts)
    api("GET", "audit/observation-plan/" + saved["id"], tenant=uuid4().hex, code=404, **opts)
    api("POST", "audit/observation-plan", spec, role="observer", code=403, **opts)
    api("POST", "audit/observation-plan", spec, modules=("independence",), code=403)
    api("POST", "audit/observation-plan", spec | {"budget": 0}, code=409, **opts)


def test_observation_plan_sdk(db, transport):  # noqa:F811
    from backend.core import issue

    _, key = issue(uuid4().hex, "manager", ["audit"])
    with Client(URL, key, transport=transport) as client:
        result = client.plan_observations(example() | {"request_id": "sdk"})
        assert client.observation_plan_result(result["id"]) == result
        assert result["result"]["status"] == "optimal"
        assert result["result"]["can_execute"] is False
