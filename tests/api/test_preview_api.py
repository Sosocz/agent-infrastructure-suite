"""Preview receipts are authorized, replayable and isolated between tenants."""

from uuid import uuid4

from ais_client import Client, mcp

from tests.api.test_sdk_products import URL, transport  # noqa:F401
from tests.test_preview_engine import model


def test_preview_receipt(api):
    payload = model() | {"request_id": "preview-one"}
    opts = {"modules": ("audit",)}
    receipt = api("POST", "audit/preview", payload, **opts)
    assert receipt["result"]["can_execute"] is False
    cases = receipt["result"]["alternatives"]["both"]
    assert cases["nominal"]["predicted_versions"] == {"catalog": "v2", "price": "v2"}
    assert cases["partial"]["predicted_versions"] == {"catalog": "v2"}
    assert api("POST", "audit/preview", payload, **opts) == receipt
    path = "audit/preview/" + receipt["id"]
    assert api("GET", path, **opts) == receipt
    api("GET", path, role="reader", code=403, **opts)
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    api("POST", "audit/preview", payload, role="reader", code=403, **opts)
    api("POST", "audit/preview", payload, modules=("topology",), code=403)
    api("POST", "audit/preview", payload | {"budget_micros": 0}, code=409, **opts)
    api("POST", "audit/preview", payload | {"authorized": ["missing"]}, code=422, **opts)


def test_preview_sdk_mcp_receipt_parity(db, transport):  # noqa:F811
    from backend.core import issue

    _, key = issue(uuid4().hex, "manager", ["audit"])
    payload = model() | {"request_id": "same-preview-across-clients"}
    with Client(URL, key, transport=transport) as client:
        receipt = client.preview(payload)
        assert client.preview_result(receipt["id"]) == receipt
        via_mcp = mcp.call_tool(client, "ais_audit_preview", payload)
        assert via_mcp["structuredContent"] == receipt
        stored = mcp.call_tool(client, "ais_audit_preview_result", {"preview_id": receipt["id"]})
        assert stored["structuredContent"] == receipt
