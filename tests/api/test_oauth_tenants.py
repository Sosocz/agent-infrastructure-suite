import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key

pytest.importorskip("mcp")
import jwt

from integrations.oauth_tenants import Grant, TenantPolicy


def test_tenant_resolution_and_rollover():
    keys = {k: generate_private_key(65537, 2048) for k in ("old", "new")}
    public = {
        kid: key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        for kid, key in keys.items()
    }
    active = {"a": "orgA", "b": "orgB"}
    calls = []

    def lookup(issuer, subject, scope):
        calls.append(subject)
        assert issuer == "https://issuer.invalid"
        if subject in active:
            return Grant(subject, active[subject], scope)

    policy = TenantPolicy(
        "https://issuer.invalid",
        "https://resource.invalid/mcp",
        "cli",
        "sync:agent",
        public,
        lookup,
    )

    def token(subject, kid):
        now = int(time.time())
        fields = {
            "sub": subject,
            "iss": policy.issuer,
            "aud": policy.audience,
            "client_id": "cli",
            "scope": policy.scope,
            "jti": "j1",
            "iat": now,
            "exp": now + 300,
            "org": "spoof",
        }
        return "Bearer " + jwt.encode(
            fields, keys[kid], algorithm="RS256", headers={"typ": "at+jwt", "kid": kid}
        )

    old = token("a", "old")
    assert policy.authorize(old).organization == "orgA"
    assert policy.authorize(token("b", "new")).organization == "orgB"
    del active["a"]
    with pytest.raises(PermissionError):
        policy.authorize(old)
    del public["old"]
    for _ in range(3):
        with pytest.raises(PermissionError):
            policy.authorize(old)
    assert calls == ["a", "b", "a"]


def test_local_multiuser_jwks(monkeypatch):
    import json

    import httpx
    from ais_client import Client
    from starlette.testclient import TestClient

    from integrations import remote
    from integrations.oauth_tenants import public_keys

    signer = generate_private_key(65537, 2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signer.public_key())) | {"kid": "one"}
    with pytest.raises(ValueError):
        public_keys({"keys": [jwk, jwk]})
    keys = public_keys({"keys": [jwk]})
    grants = {s: Grant(s, s.upper(), "sync:agent") for s in ("a", "b")}
    policy = TenantPolicy(
        "https://issuer.invalid",
        "https://local.invalid/mcp",
        "cli",
        "sync:agent",
        keys,
        lambda iss, sub, scope: grants.get(sub),
    )
    calls = []
    upstream_org = {"a": "A", "b": "B"}

    def make_client(url, key):
        def answer(request):
            calls.append(key)
            return httpx.Response(
                200,
                json={
                    "key_id": key,
                    "organization": upstream_org[key],
                    "modules": ["sync"],
                    "role": "agent",
                },
            )

        return Client(url, key, transport=httpx.MockTransport(answer))

    monkeypatch.setattr(remote, "Client", make_client)
    app = remote.tenant_gateway(
        policy=policy,
        bindings={g: (s, s) for s, g in grants.items()},
        api_url="https://api.invalid",
        product="sync",
        role="agent",
        host="local.invalid",
        origin="https://local.invalid",
    )
    now = int(time.time())
    with TestClient(app, base_url="https://local.invalid") as client:

        def request(subject):
            token = jwt.encode(
                {
                    "iss": policy.issuer,
                    "sub": subject,
                    "aud": policy.audience,
                    "client_id": "cli",
                    "scope": policy.scope,
                    "jti": "1",
                    "iat": now,
                    "exp": now + 120,
                },
                signer,
                algorithm="RS256",
                headers={"typ": "at+jwt", "kid": "one"},
            )
            return client.post(
                "/mcp",
                headers={
                    "Origin": "https://local.invalid",
                    "Authorization": "Bearer " + token,
                    "Accept": "application/json, text/event-stream",
                },
                json={"jsonrpc": "2.0", "method": "tools/list", "id": 1},
            )

        for subject in ("a", "b"):
            assert request(subject).json()["result"]["tools"]
        upstream_org["a"] = "B"
        assert request("a").json()["result"]["tools"] == []
        upstream_org["a"] = "A"
        assert request("a").json()["result"]["tools"]
        del grants["a"]
        assert request("a").status_code == 401
        keys.clear()
        assert request("b").status_code == 401
        assert calls == ["a", "b", "a", "a"]
