import json
from uuid import uuid4

from ais_client import Client, mcp
from ais_client.latent import prepare, retrieve

from tests.api.test_sdk_products import URL, transport  # noqa: F401


def test_mcp_import_and_fetch_retained_signature(transport, db):  # noqa: F811
    from backend.core import issue

    owner = uuid4().hex
    vectors = [[1, 0], [0, 1]]
    args = prepare(vectors[1], vectors, "ordered-anchors-r1", retain=True)

    def call(client, name, arguments):
        result = mcp.handle(
            client,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            },
        )["result"]
        return result

    with Client(URL, issue(owner, "manager")[1], transport=transport) as client:
        response = call(client, "ais_import_transfer", args)
        assert not response["isError"], response
        transfer_id = json.loads(response["content"][0]["text"])["id"]

    with Client(URL, issue(owner, "reader")[1], transport=transport) as client:
        response = call(client, "ais_get_transfer", {"transfer_id": transfer_id})
        assert not response["isError"], response
        receipt = json.loads(response["content"][0]["text"])
        assert receipt["manifest"] == {
            **args["manifest"],
            "constraints": [],
            "schema_version": "1.0",
        }
        assert retrieve(receipt, vectors, vectors, "ordered-anchors-r1") == 1
        assert receipt["scope"] == "artifact_integrity_only"

    with Client(URL, issue(uuid4().hex, "reader")[1], transport=transport) as client:
        assert call(client, "ais_get_transfer", {"transfer_id": transfer_id})["isError"]


def test_invalid_retained_signature(api):
    args = prepare([1], [[1]], "pair", retain=True)
    args["manifest"]["relative_signature"]["content_b64"] = "AA=="
    api("POST", "transfers/export", args["manifest"], code=422)
