import pytest

from backend.engines.transfers import plan
from integrations.transfer.latent import prepare, retrieve


def test_relative_signatures_across_widths():
    args = prepare([0, 1], [[1, 0], [0, 1]], "pair")
    assert plan(args["manifest"]["dependencies"], args["manifest"]["completed"])[
        "required_results"
    ] == ["relative-cosine-v1/pair"]
    vectors = [[0, 1, 0], [0, 0, 1]]
    assert retrieve(args, vectors, vectors, "pair") == 1
    with pytest.raises(ValueError):
        retrieve(args, vectors, vectors, "other")
    args["content_b64"]["relative-cosine-v1/pair"] = "AAAA"
    with pytest.raises(ValueError):
        retrieve(args, vectors, vectors, "pair")


def test_bad_embeddings():
    for value in (0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            prepare([value], [[1]], "pair")


def test_mcp_to_http_import():
    import json

    import httpx
    from ais_client import Client, mcp

    arguments = prepare([1], [[1]], "fixture")
    requests = []

    def respond(request):
        requests.append((request.method, request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"id": "test-transfer"})

    with Client("https://ais.test", "test-key", transport=httpx.MockTransport(respond)) as client:
        response = mcp.handle(
            client,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "ais_import_transfer", "arguments": arguments},
            },
        )
    assert not response["result"]["isError"]
    assert requests == [
        (
            "POST",
            "/v1/transfers/import",
            {**arguments["manifest"], "content_b64": arguments["content_b64"]},
        )
    ]
