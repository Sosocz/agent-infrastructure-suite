import httpx
import pytest
from ais_client import APIError, Client


@pytest.mark.parametrize("base", ["http://example.org", "https://u:p@example.org", "file:///tmp"])
def test_endpoint(base):
    with pytest.raises(ValueError):
        Client(base, "example")


def test_transport():
    def handle(req):
        assert req.headers["x-api-key"] == "example"
        assert req.url.path == "/prefix/v1/jobs"
        assert req.url.params["offset"] == "20"
        return httpx.Response(200, json=[{"id": "abc"}])

    with Client(
        "https://example.org/prefix/", "example", transport=httpx.MockTransport(handle)
    ) as c:
        assert c.list_jobs(offset=20) == [{"id": "abc"}]
        with pytest.raises(ValueError):
            c.costs("../jobs")


def test_no_redirect_or_raw_error():
    def handle(req):
        return httpx.Response(307, headers={"location": "https://other.invalid"}, text="sensitive")

    with Client("https://example.org", "example", transport=httpx.MockTransport(handle)) as c:
        with pytest.raises(APIError) as error:
            c.list_jobs()
        assert error.value.status == 307 and "sensitive" not in str(error.value)


def test_certificate():
    import json

    def handle(req):
        if req.url.path == "/v1/jobs":
            assert json.loads(req.content)["expected_sources"] == ["a"]
        elif req.url.path.endswith("inspection-plan"):
            assert json.loads(req.content) == {"prices": {"b": 4}, "available_micros": 5}
        else:
            assert req.url.path == "/v1/jobs/j/certificate" and req.method == "GET"
        return httpx.Response(200, json={"id": "j"})

    with Client("https://example.org", "example", transport=httpx.MockTransport(handle)) as client:
        job = client.create_job({"b": 1}, expected_sources=["a"])["id"]
        client.inspection_plan(job, {"b": 4}, available_micros=5)
        client.certificate(job)


@pytest.mark.parametrize("product", ["verify", "audit"])
def test_mcp_checks_signed_decisions_against_current_state(product):
    import json

    from ais_client import mcp

    name = f"ais_{product}_check"
    envelope = {
        "payloadType": "application/vnd.ais.mission-certificate.v1+json",
        "payload": "e30=",
        "signatures": [{"keyid": "a" * 64, "sig": "b" * 88}],
    }

    def catalogue(role, module):
        grants = {"role": role, "modules": [module]}
        return {tool["name"]: tool for tool in mcp.describe_grants(grants)}

    tool = catalogue("manager", product)[name]
    assert tool["annotations"]["readOnlyHint"]
    assert set(tool["inputSchema"]["required"]) == {"job_id", "certificate"}
    assert name not in catalogue("observer", product)
    assert name not in catalogue("manager", "audit" if product == "verify" else "verify")

    def handle(req):
        assert req.method == "POST" and req.url.path == f"/v1/{product}/j/check"
        assert json.loads(req.content) == envelope
        return httpx.Response(200, json={"current_validity": "revoked"})

    with Client("https://example.org", "example", transport=httpx.MockTransport(handle)) as client:
        args = {"job_id": "j", "certificate": envelope}
        result = mcp.call_tool(client, name, args)
        assert (
            not result["isError"] and result["structuredContent"]["current_validity"] == "revoked"
        )
        assert mcp.call_tool(client, name, {"job_id": "j"})["isError"]


def test_private_authority_is_the_only_one_trusted(monkeypatch, tmp_path):
    import ssl

    import ais_client

    seen = []
    real = ssl.create_default_context
    monkeypatch.setattr(ssl, "create_default_context", lambda **k: seen.append(k) or real())
    monkeypatch.delenv("AIS_CA_FILE", raising=False)
    ais_client.Client("https://api.example", "key").close()
    assert {"cafile": "authority.crt"} not in seen
    monkeypatch.setenv("AIS_CA_FILE", "authority.crt")
    ais_client.Client("https://api.example", "key").close()
    assert {"cafile": "authority.crt"} in seen
    monkeypatch.setenv("AIS_CA_FILE", str(tmp_path / "missing.crt"))
    monkeypatch.setattr(ssl, "create_default_context", real)
    with pytest.raises(OSError):
        ais_client.Client("https://api.example", "key")
