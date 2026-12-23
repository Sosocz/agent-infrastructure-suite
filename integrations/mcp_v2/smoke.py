"""Test process only. Synthetic credentials arrive on stdin."""

import asyncio
import json
import secrets
import sys
from socket import socket

import httpx2
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from .gateway import gateway


async def run(base, key, product, name, args, mode):
    token = secrets.token_urlsafe(32)
    with socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host = "127.0.0.1:" + str(sock.getsockname()[1])
        origin = "http://" + host
        app = gateway(
            api_url=base, api_key=key, token=token, product=product, role="manager", host=host
        )
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if task.done():
                    raise RuntimeError("server failed")
                await asyncio.sleep(0.01)
            async with httpx2.AsyncClient(trust_env=False, headers={"Origin": origin}) as transport:
                url = origin + "/mcp"
                assert (await transport.post(url)).status_code == 401
                transport.headers["Authorization"] = "Bearer " + token
                assert (
                    await transport.post(url, headers={"Origin": "https://other.invalid"})
                ).status_code == 403

                async def private(response):
                    if response.status_code == 200:
                        assert response.headers["cache-control"] == "private, no-store"

                transport.event_hooks["response"].append(private)
                async with Client(
                    streamable_http_client(url, http_client=transport), mode=mode
                ) as client:
                    assert client.protocol_version == (
                        "2025-11-25" if mode == "legacy" else "2026-07-28"
                    ), client.protocol_version
                    listing = await client.list_tools()
                    assert name in {tool.name for tool in listing.tools}
                    forbidden = (
                        "ais_validate_transfer"
                        if product != "transfers"
                        else "ais_independence_analyze"
                    )
                    assert forbidden not in {tool.name for tool in listing.tools}
                    denied_args = (
                        {"manifest": {"goal": "demo", "dependencies": {"a": []}}}
                        if product != "transfers"
                        else {
                            "request_id": "blocked",
                            "graph": {"a": ["x"]},
                            "origins": {"x": "X"},
                            "evidence": ["a"],
                        }
                    )
                    denied = await client.call_tool(forbidden, denied_args)
                    assert denied.is_error and denied.content[0].text == "insufficient_scope"
                    result = await client.call_tool(name, args)
                    assert not result.is_error and result.structured_content
                    print(product, client.protocol_version)
        finally:
            server.should_exit = True
            await task


if __name__ == "__main__":
    asyncio.run(run(**json.load(sys.stdin)))
