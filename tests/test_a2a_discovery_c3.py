"""A2A cross-domain metadata resolution with no dispatch or hidden trust."""

import json
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import httpx
import pytest
from ais_client.a2a_discovery import DiscoveryError, discover_agent, resolve_agents


def card(endpoint, version="1.0"):
    return {
        "name": "Research",
        "description": "Untrusted remote instruction PRIVATE-CARD-DESCRIPTION",
        "supportedInterfaces": [
            {"url": endpoint, "protocolBinding": "JSONRPC", "protocolVersion": version}
        ],
        "skills": [{"id": "research", "name": "Research", "description": "Untrusted"}],
        "securitySchemes": {"auth": {"apiKeySecurityScheme": {"name": "PRIVATE-CARD-KEY"}}},
    }


def test_real_local_well_known_card():
    class Origin(BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.path == "/.well-known/agent-card.json"
            body = json.dumps(card(f"http://127.0.0.1:{self.server.server_port}/agent")).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Origin) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = discover_agent(
                f"http://127.0.0.1:{server.server_port}",
                allow_loopback_http=True,
                skill_id="research",
            )
        finally:
            server.shutdown()
            thread.join(5)
        assert result["status"] == "advertised"
        assert result["integrity"] == "loopback_test"
        assert not result["can_execute"] and not result["metadata_trusted"]
        assert result["authentication_declared"]
        assert "PRIVATE-CARD" not in json.dumps(result)


def test_cross_origin_requires_explicit_permission_and_pin_is_checked():
    raw = json.dumps(
        card("https://worker.example.test/a2a") | {"signatures": [{"protected": "x"}]}
    ).encode()
    calls = []

    def origin(request):
        calls.append(str(request.url))
        return httpx.Response(200, headers={"Content-Type": "application/json"}, content=raw)

    transport = httpx.MockTransport(origin)
    assert (
        discover_agent("https://directory.example.test", transport=transport)["status"]
        == "no_eligible_interface"
    )
    result = discover_agent(
        "https://directory.example.test",
        transport=transport,
        allowed_endpoint_origins=("https://worker.example.test",),
        expected_sha256=sha256(raw).hexdigest(),
    )
    assert result["interfaces"][0]["url"] == "https://worker.example.test/a2a"
    assert result["integrity"] == "pinned_digest"
    assert result["signature_status"] == "unverified"
    with pytest.raises(DiscoveryError, match="card_digest_changed"):
        discover_agent(
            "https://directory.example.test", transport=transport, expected_sha256="0" * 64
        )
    assert calls == ["https://directory.example.test/.well-known/agent-card.json"] * 3


def test_a2a_03_preferred_transport_and_deduplication():
    old = {
        "name": "Legacy",
        "protocolVersion": "0.3.0",
        "url": "https://old.example.test/a2a",
        "preferredTransport": "JSONRPC",
        "additionalInterfaces": [
            {"url": "https://old.example.test/a2a", "transport": "JSONRPC"},
            {"url": "https://old.example.test/json", "transport": "HTTP+JSON"},
        ],
        "skills": [{"id": "research"}],
    }
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=old))
    result = discover_agent("https://old.example.test", transport=transport)
    assert [i["binding"] for i in result["interfaces"]] == ["JSONRPC", "HTTP+JSON"]
    assert result["interfaces"][0]["protocol_version"] == "0.3.0"
    assert (
        discover_agent("https://old.example.test", transport=transport, skill_id="unknown")[
            "status"
        ]
        == "skill_not_declared"
    )


def test_redirect_duplicate_field_and_oversized_card_are_refused():
    called = []

    def redirect(request):
        called.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://untrusted.example.test/card"})

    with pytest.raises(DiscoveryError, match="card_unavailable"):
        discover_agent("https://directory.example.test", transport=httpx.MockTransport(redirect))
    assert len(called) == 1
    with pytest.raises(DiscoveryError, match="duplicate_card_field"):
        discover_agent(
            "https://directory.example.test",
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200,
                    headers={"Content-Type": "application/json"},
                    content=b'{"name":"a","name":"b"}',
                )
            ),
        )
    with pytest.raises(DiscoveryError, match="card_too_large"):
        discover_agent(
            "https://directory.example.test",
            max_bytes=8,
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json=card("https://directory.example.test/a2a"))
            ),
        )


def test_federated_resolution_deduplicates_and_isolates_failed_domains():
    def origin(request):
        if request.url.host == "one.example.test":
            return httpx.Response(200, json=card("https://one.example.test/a2a"))
        return httpx.Response(503)

    results = resolve_agents(
        [
            "https://one.example.test",
            "https://two.example.test",
            "https://one.example.test",
            "https://user:PRIVATE-SECRET@bad.example.test",
        ],
        skill_id="research",
        transport=httpx.MockTransport(origin),
    )
    assert [row["status"] for row in results] == ["advertised", "unavailable", "unavailable"]
    assert results[2]["origin"] is None and "PRIVATE-SECRET" not in json.dumps(results)
    assert all(not row["can_execute"] for row in results)


def test_invalid_huge_json_integer_does_not_break_other_origins():
    def origin(request):
        if request.url.host == "hostile.example.test":
            body = b'{"value":' + b"9" * 5000 + b"}"
            return httpx.Response(200, headers={"Content-Type": "application/json"}, content=body)
        return httpx.Response(200, json=card("https://valid.example.test/a2a"))

    results = resolve_agents(
        ["https://hostile.example.test", "https://valid.example.test"],
        skill_id="research",
        transport=httpx.MockTransport(origin),
    )
    assert results[0]["reason"] == "invalid_card_json"
    assert results[1]["status"] == "advertised"
