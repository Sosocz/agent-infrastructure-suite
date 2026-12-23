import time

import httpx
import pytest
from ais_client import Client
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from starlette.testclient import TestClient

pytest.importorskip("mcp")
import jwt

from integrations.oauth import Resource
from integrations.remote import gateway


def test_offline_resource_server(monkeypatch):
    key = generate_private_key(65537, 2048)
    pub = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    host = "127.0.0.1:8791"
    base = "http://" + host
    resource = Resource(
        "https://issuer.invalid", base + "/mcp", "observer", "client", "verify:observer", pub
    )
    cfg = {
        "api_url": base,
        "api_key": "ais_" + "x" * 43,
        "product": "verify",
        "role": "observer",
        "host": host,
        "origin": base,
        "oauth": resource,
    }
    with pytest.raises(ValueError):
        gateway(**cfg, token="other")
    now = int(time.time())
    fields = {
        "iss": resource.issuer,
        "sub": resource.subject,
        "aud": resource.audience,
        "exp": now + 120,
        "iat": now,
        "jti": "unique",
        "client_id": "client",
        "scope": resource.scope,
    }
    with TestClient(gateway(**cfg), base_url=base) as client:
        meta = "/.well-known/oauth-protected-resource/mcp"
        assert client.get(meta).json()["resource"] == base + "/mcp"
        response = client.post("/mcp", headers={"Origin": base})
        assert response.status_code == 401 and meta in response.headers["WWW-Authenticate"]
        for change, status in [
            ({}, 200),
            ({"jti": ""}, 401),
            ({"jti": "  "}, 401),
            ({"jti": 1}, 401),
            ({"nbf": now + 300}, 401),
            ({"exp": now - 1}, 401),
            ({"aud": base}, 401),
            ({"client_id": "x"}, 401),
            ({"sub": "x"}, 401),
            ({"iss": "https://other.invalid"}, 401),
            ({"scope": "verify:manager"}, 403),
            ({"scope": "verify:observer audit:manager"}, 403),
        ]:
            bearer = jwt.encode(fields | change, key, algorithm="RS256", headers={"typ": "at+jwt"})
            r = client.post(
                "/mcp",
                headers={
                    "Authorization": "bearer " + bearer,
                    "Origin": base,
                    "Accept": "application/json, text/event-stream",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            )
            assert r.status_code == status
            if status == 200:
                assert "result" in r.json()
                seen = []

                def upstream(request, seen=seen):
                    seen.append(request)
                    return httpx.Response(200, json={"role": "observer", "modules": ["verify"]})

                monkeypatch.setattr(
                    "integrations.remote.Client",
                    lambda url, key: Client(url, key, transport=httpx.MockTransport(upstream)),
                )
                response = client.post(
                    "/mcp",
                    headers={
                        "Origin": base,
                        "Authorization": "BeArEr " + bearer,
                        "Accept": "application/json, text/event-stream",
                    },
                    json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                )
                assert response.status_code == 200 and len(seen) == 1
                assert seen[0].headers["X-API-Key"] == cfg["api_key"]
                assert "Authorization" not in seen[0].headers
                assert bearer.encode() not in seen[0].content
                for name, value, code in [
                    ("Origin", base, 403),
                    ("Host", host, 403),
                    ("Authorization", "Bearer " + bearer, 401),
                ]:
                    headers = [
                        ("Origin", base),
                        ("Host", host),
                        ("Authorization", "Bearer " + bearer),
                        (name, value),
                    ]
                    assert client.post("/mcp", headers=headers).status_code == code
