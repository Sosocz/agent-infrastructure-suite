from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from ais_client import Client
from sqlalchemy import text

from backend.engines.preview import Preview, preview_action
from tests.api.test_sdk_products import URL, transport  # noqa:F401
from tests.test_preview_engine import model


def test_preview_matches_engine_and_enforces_current_grants(api):
    payload = model() | {"request_id": "preview-c3"}
    opts = {"modules": ("audit",)}
    receipt = api("POST", "audit/preview", payload, **opts)
    expected = preview_action(Preview.model_validate(model()))
    assert receipt["result"] == expected | {"operation": "preview_v1"}
    assert receipt["result"]["can_execute"] is False
    assert api("POST", "audit/preview", payload, **opts) == receipt
    path = "audit/preview/" + receipt["id"]
    assert api("GET", path, **opts) == receipt
    api("GET", path, role="reader", code=403, **opts)
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    api("POST", "audit/preview", payload, role="reader", code=403, **opts)
    api("POST", "audit/preview", payload, role="observer", code=403, **opts)
    api("POST", "audit/preview", payload, modules=("topology",), code=403)
    api("POST", "audit/preview", payload | {"budget_micros": 0}, code=409, **opts)
    api("POST", "audit/preview", payload | {"budget_micros": True}, code=422, **opts)


def test_concurrent_preview_retry_records_one_result(db, transport):  # noqa:F811
    from backend.core import issue

    org = uuid4().hex
    _, key = issue(org, "manager", ["audit"])
    payload = model() | {"request_id": "concurrent-preview"}
    with Client(URL, key, transport=transport) as client:

        def request(_):
            return client._call("POST", "audit/preview", payload)

        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(request, range(8)))
    assert results == [results[0]] * 8
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": org})
        count = conn.execute(
            text("SELECT count(*) FROM resources WHERE org=:org AND kind='audit' AND id=:id"),
            {"org": org, "id": results[0]["id"]},
        ).scalar_one()
    assert count == 1
