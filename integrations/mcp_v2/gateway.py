"""Isolated SDK 2 adapter. Explicit local origins and single-principal credentials."""

import hmac
import re
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import anyio
import httpx
from ais_client import APIError, Client, mcp
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import Response
from starlette.routing import Route


def gateway(*, api_url, api_key, token, product, role, host):
    origin = "http://" + host
    url = urlsplit(api_url)
    if (
        not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}", host)
        or url.hostname != "127.0.0.1"
        or url.scheme != "http"
        or url.username is not None
        or url.query
        or url.fragment
    ):
        raise ValueError("loopback only")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{43,128}", token) or token == api_key:
        raise ValueError("separate gateway credential required")

    def dispatch(params=None):
        with Client(api_url, api_key) as client:
            grants = client.capabilities()
            if grants["role"] != role or grants["modules"] != [product]:
                raise PermissionError
            listed = mcp.describe_grants(grants)
            if params is None:
                return types.ListToolsResult(tools=[types.Tool.model_validate(i) for i in listed])
            if params.name not in {i["name"] for i in listed}:
                raise PermissionError
            return types.CallToolResult.model_validate(
                mcp.call_tool(client, params.name, params.arguments or {})
            )

    async def tools(ctx, params):
        try:
            return await anyio.to_thread.run_sync(dispatch)
        except (APIError, httpx.RequestError, PermissionError, ValueError):
            return types.ListToolsResult(tools=[])

    async def call(ctx, params):
        try:
            return await anyio.to_thread.run_sync(dispatch, params)
        except (APIError, httpx.RequestError, PermissionError, ValueError) as err:
            return types.CallToolResult(
                content=[
                    types.TextContent(
                        type="text",
                        text="insufficient_scope"
                        if isinstance(err, PermissionError)
                        else "unavailable",
                    )
                ],
                is_error=True,
            )

    server = Server(
        "ais-" + product,
        on_list_tools=tools,
        on_call_tool=call,
        get_tool_input_schema=lambda name: mcp.TOOLS[name][1] if name in mcp.TOOLS else None,
    )
    manager = StreamableHTTPSessionManager(
        app=server,
        stateless=True,
        json_response=True,
        max_request_body_size=2 * 1024**2,
        security_settings=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=[host], allowed_origins=[origin]
        ),
    )

    class Endpoint:
        async def __call__(self, scope, receive, send):
            headers = Headers(scope=scope)
            if headers.getlist("host") != [host] or headers.getlist("origin") != [origin]:
                return await Response(status_code=403)(scope, receive, send)
            credentials = headers.getlist("authorization")
            if (
                len(credentials) != 1
                or credentials[0][:7].lower() != "bearer "
                or not hmac.compare_digest(credentials[0][7:].encode("latin-1"), token.encode())
            ):
                return await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(
                    scope, receive, send
                )
            if scope["method"] != "POST":
                return await Response(status_code=405, headers={"Allow": "POST"})(
                    scope, receive, send
                )
            if "mcp-session-id" in headers or len(headers.getlist("mcp-protocol-version")) > 1:
                return await Response(status_code=400)(scope, receive, send)
            clean = [
                (k, v)
                for k, v in scope["headers"]
                if k.lower() not in (b"authorization", b"cookie", b"x-api-key")
            ]

            async def private(message):
                if message["type"] == "http.response.start":
                    MutableHeaders(scope=message)["Cache-Control"] = "private, no-store"
                await send(message)

            await manager.handle_request(scope | {"headers": clean}, receive, private)

    @asynccontextmanager
    async def lifespan(app):
        async with manager.run():
            yield

    app = Starlette(routes=[Route("/mcp", Endpoint())], lifespan=lifespan)
    app.router.redirect_slashes = False
    return app
