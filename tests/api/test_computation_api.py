from uuid import uuid4

from tests.independent.test_computation import example


def test_computation_packet_reexecutes_with_tenant_scope(api):
    opts = {"modules": ("audit",)}
    spec = example() | {"request_id": "compute"}
    saved = api("POST", "audit/computation", spec, **opts)
    assert saved["result"]["outputs"]["answer"] == "64"
    assert api("POST", "audit/computation", spec, **opts) == saved
    assert api("GET", "audit/computation/" + saved["id"], **opts) == saved
    replay = api(
        "POST",
        "audit/computation",
        saved["result"]["packet"]
        | {
            "request_id": "packet-replay",
        },
        **opts,
    )
    assert replay["result"]["expression_sha256"] == saved["result"]["expression_sha256"]
    api("GET", "audit/computation/" + saved["id"], tenant=uuid4().hex, code=404, **opts)
    api("GET", "audit/drift/" + saved["id"], code=404, **opts)
    api("GET", "audit/observation-plan/" + saved["id"], code=404, **opts)
    api("POST", "audit/computation", spec, role="observer", code=403, **opts)
    api("POST", "audit/computation", spec, modules=("independence",), code=403)
