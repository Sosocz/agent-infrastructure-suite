from uuid import uuid4

from tests.independent.test_computation import example


def test_compact_receipt_packet_replay_and_namespaces(api):
    spec = example() | {"request_id": "same-request", "outputs": ["one", "two", "answer"]}
    opts = {"modules": ("audit",)}
    source = api("POST", "audit/computation", spec, **opts)
    compact = api("POST", "audit/compact-computation", spec, **opts)
    assert compact["id"] != source["id"]
    assert compact["result"]["outputs"] == source["result"]["outputs"]
    assert compact["result"]["expression_sha256"] == source["result"]["expression_sha256"]
    result = compact["result"]
    replay = api(
        "POST", "audit/computation", result["packet"] | {"request_id": "replay-compact"}, **opts
    )
    for name, alias in result["output_aliases"].items():
        assert replay["result"]["outputs"][alias] == result["outputs"][name]
        assert replay["result"]["expression_sha256"][alias] == result["expression_sha256"][name]
    path = "audit/compact-computation/" + compact["id"]
    assert api("GET", path, **opts) == compact
    assert api("POST", "audit/compact-computation", spec, **opts) == compact
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    api("GET", path, role="reader", code=403, **opts)
    api("GET", "audit/computation/" + compact["id"], code=404, **opts)
    api("POST", "audit/compact-computation", spec | {"max_result_bits": 128}, code=409, **opts)
