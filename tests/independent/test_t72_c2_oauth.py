"""T72-C2. In-process MCP to real API and PostgreSQL. Temporary keys only."""

import time
from uuid import uuid4

import pytest
from ais_client import Client
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from starlette.testclient import TestClient

from tests.api.test_sdk_products import transport  # noqa: F401
from tests.independent.test_t72_c2_billing import PAYLOAD

pytest.importorskip("mcp")
jwt = pytest.importorskip("jwt")


def test_two_members_same_request_id_replay_and_authority_change(transport, monkeypatch):  # noqa: F811
    from backend.core import issue, revoke
    from integrations import remote
    from integrations.oauth_tenants import Grant, TenantPolicy

    issuer = "https://issuer.invalid"
    origin = "https://local.invalid"
    signer = generate_private_key(65537, 2048)
    pub = signer.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    grants = {s: Grant(s, uuid4().hex, "independence:manager") for s in ("a", "b")}
    credentials = {g: issue(g.organization, "manager", ["independence"]) for g in grants.values()}
    policy = TenantPolicy(
        issuer,
        origin + "/mcp",
        "app",
        "independence:manager",
        {"local": pub},
        lambda iss, sub, scope: grants.get(sub),
    )
    monkeypatch.setattr(remote, "Client", lambda url, key: Client(url, key, transport=transport))
    app = remote.tenant_gateway(
        policy=policy,
        bindings=credentials,
        api_url="http://127.0.0.1",
        product="independence",
        role="manager",
        host="local.invalid",
        origin=origin,
    )
    now = int(time.time())
    with TestClient(app, base_url=origin) as client:

        def call(subject, name="analyze", args=PAYLOAD, status=200):
            token = jwt.encode(
                {
                    "iss": issuer,
                    "sub": subject,
                    "aud": policy.audience,
                    "client_id": "app",
                    "scope": policy.scope,
                    "jti": uuid4().hex,
                    "iat": now,
                    "exp": now + 120,
                },
                signer,
                algorithm="RS256",
                headers={"typ": "at+jwt", "kid": "local"},
            )
            result = client.post(
                "/mcp",
                headers={
                    "Origin": origin,
                    "Authorization": "Bearer " + token,
                    "Accept": "application/json, text/event-stream",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "ais_independence_" + name, "arguments": args},
                },
            )
            assert result.status_code == status
            if status == 200:
                return result.json()["result"]

        a = call("a")["structuredContent"]
        b = call("b")["structuredContent"]
        assert a["id"] != b["id"]
        assert call("a")["structuredContent"] == a
        assert call("b", "result", {"id": a["id"]})["isError"]
        assert call("b", "result", {"id": b["id"]})["structuredContent"] == b
        assert revoke(credentials[grants["a"]][0])
        assert call("a")["isError"]
        assert call("b")["structuredContent"] == b
        grants.pop("b")
        call("b", status=401)
