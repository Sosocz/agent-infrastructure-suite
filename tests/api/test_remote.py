import asyncio
import secrets
from contextlib import contextmanager
from socket import socket
from threading import Thread
from time import sleep
from uuid import uuid4

import httpx
import pytest
import uvicorn

from demos.loopback import local_server
from tests.api.test_analysis import GRAPH

pytest.importorskip("mcp")
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from integrations.remote import gateway


@contextmanager
def bridge(**config):
    with socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host = f"127.0.0.1:{sock.getsockname()[1]}"
        origin = "http://" + host
        app = gateway(**config, host=host, origin=origin)
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
        t = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        t.start()
        try:
            for _ in range(300):
                if server.started:
                    break
                sleep(0.02)
            assert server.started
            yield origin
        finally:
            server.should_exit = True
            t.join(8)


def test_official_client(db, caplog):
    from backend.core import issue, revoke

    org = uuid4().hex
    kid, key = issue(org, "manager", ["independence"])
    token = secrets.token_urlsafe(32)
    try:
        with (
            local_server() as base,
            bridge(
                api_url=base, api_key=key, token=token, role="manager", product="independence"
            ) as origin,
        ):
            url = origin + "/mcp"
            auth = {"Origin": origin, "Authorization": "Bearer " + token}
            with httpx.Client(trust_env=False) as c:
                for headers, code in [
                    ({"Origin": origin}, 401),
                    ({"Origin": origin, "Mcp-Session-Id": "old"}, 401),
                    ({"Authorization": auth["Authorization"]}, 403),
                    (auth | {"Origin": "https://invalid.example"}, 403),
                    (auth | {"Host": "invalid.example"}, 403),
                    (auth | {"Authorization": "Bearer " + key}, 401),
                    (auth | {"Mcp-Protocol-Version": "unsupported"}, 400),
                    (auth | {"Mcp-Session-Id": "old"}, 400),
                ]:
                    assert c.post(url, headers=headers, json={}).status_code == code

            async def check():
                async with (
                    httpx.AsyncClient(headers=auth, trust_env=False) as c,
                    streamable_http_client(url, http_client=c) as (read, write, sid),
                    ClientSession(read, write) as session,
                ):
                    await session.initialize()
                    assert sid() is None
                    tools = await session.list_tools()
                    assert {t.name for t in tools.tools} == {
                        "ais_independence_analyze",
                        "ais_independence_result",
                        "ais_independence_qualify_quorum",
                    }
                    forbidden = await session.call_tool("ais_verify_finalize", {"id": "a" * 32})
                    assert forbidden.isError
                    first = await session.call_tool("ais_independence_analyze", GRAPH)
                    second = await session.call_tool("ais_independence_analyze", GRAPH)
                    assert (
                        not first.isError
                        and first.structuredContent["id"] == second.structuredContent["id"]
                    )
                    assert first.structuredContent == second.structuredContent
                    revoke(kid)
                    assert not (await session.list_tools()).tools

            asyncio.run(check())
    finally:
        revoke(kid)
    assert token not in caplog.text and key not in caplog.text
