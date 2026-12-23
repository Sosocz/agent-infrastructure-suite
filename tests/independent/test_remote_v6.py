"""Check credential boundaries with synthetic values and no external network."""

import secrets

import httpx
import pytest
from ais_client import Client
from starlette.testclient import TestClient

pytest.importorskip("mcp")
from integrations import remote


def test_separate_upstream_and_bridge_credentials(monkeypatch):
    bridge, upstream, extra = (secrets.token_urlsafe(32) for _ in range(3))
    host = "127.0.0.1:8791"
    origin = "http://" + host
    params = {
        "product": "independence",
        "role": "manager",
        "host": host,
        "origin": origin,
        "api_url": "https://upstream.invalid",
        "api_key": upstream,
    }
    with pytest.raises(ValueError):
        remote.gateway(token=upstream, **params)
    grants = {"modules": ["independence"], "role": "manager"}
    seen = []

    def upstream_request(request):
        assert request.url.path.endswith("/capabilities")
        seen.append(
            (
                request.headers.get("x-api-key") == upstream,
                "authorization" not in request.headers and "cookie" not in request.headers,
            )
        )
        return httpx.Response(200, json=grants)

    def test_client(url, key):
        return Client(url, key, transport=httpx.MockTransport(upstream_request))

    monkeypatch.setattr(remote, "Client", test_client)
    app = remote.gateway(token=bridge, **params)
    headers = {
        "Origin": origin,
        "Authorization": "Bearer " + bridge,
        "Accept": "application/json, text/event-stream",
        "Cookie": "client=" + extra,
        "X-API-Key": extra,
    }
    request = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}
    with TestClient(app, base_url=origin) as channel:
        denied = channel.post(
            "/mcp", headers=headers | {"Authorization": "Bearer " + upstream}, json=request
        )
        assert denied.status_code == 401 and not seen
        response = channel.post("/mcp", headers=headers, json=request)
        assert response.status_code == 200 and len(response.json()["result"]["tools"]) == 3
        assert all(value not in response.text for value in (bridge, upstream, extra))
        grants["modules"].append("verify")
        assert channel.post("/mcp", headers=headers, json=request).json()["result"]["tools"] == []
    assert seen == [(True, True), (True, True)]
