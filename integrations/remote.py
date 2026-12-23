"""Single-principal Streamable HTTP bridge. No local runner or workstation tools."""

import hmac
import os
import re
from contextlib import AsyncExitStack, asynccontextmanager

import anyio
import httpx
import uvicorn
from ais_client import APIError, Client, mcp
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.version import SUPPORTED_PROTOCOL_VERSIONS
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.routing import Route


def gateway(
    *,
    api_url,
    api_key,
    token=None,
    product,
    role,
    host,
    origin,
    oauth=None,
    expected_key_id=None,
    expected_organization=None,
):
    """One audience-specific bridge secret and one distinct, narrowly scoped API key."""
    if oauth is not None:
        if (
            token is not None
            or oauth.scope != f"{product}:{role}"
            or oauth.audience not in {f"http://{host}/mcp", f"https://{host}/mcp"}
        ):
            raise ValueError("ambiguous or mismatched OAuth profile")
    elif not re.fullmatch(r"[a-zA-Z0-9_-]{43,128}", token or "") or token == api_key:
        raise ValueError("use a separate random gateway token")
    if not host or "*" in host or not origin or "*" in origin or origin == "null":
        raise ValueError("exact host and origin required")
    server = Server("ais-" + product)
    manager = StreamableHTTPSessionManager(
        app=server,
        stateless=True,
        json_response=True,
        max_request_body_size=2 * 1024**2,
        security_settings=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=[host], allowed_origins=[origin]
        ),
    )
    auth = token.encode("ascii") if token else None

    def dispatch(name=None, args=None):
        with Client(api_url, api_key) as client:
            grants = client.capabilities()
            if expected_key_id is not None and grants.get("key_id") != expected_key_id:
                raise PermissionError
            if (
                expected_organization is not None
                and grants.get("organization") != expected_organization
            ):
                raise PermissionError
            if grants["role"] != role or grants["modules"] != [product]:
                raise PermissionError
            # Re-evaluate the exact grant on each call, independent of SDK schema caching.
            listed = mcp.describe_grants(grants)
            if name is None:
                return [types.Tool.model_validate(item) for item in listed]
            if name not in {item["name"] for item in listed}:
                raise PermissionError
            return types.CallToolResult.model_validate(mcp.call_tool(client, name, args))

    @server.list_tools()
    async def tools():
        try:
            return await anyio.to_thread.run_sync(dispatch)
        except (APIError, httpx.RequestError, PermissionError, ValueError):
            return []

    @server.call_tool()
    async def call(name, arguments):
        try:
            return await anyio.to_thread.run_sync(dispatch, name, arguments)
        except (APIError, httpx.RequestError, PermissionError, ValueError) as exc:
            code = "insufficient_scope" if isinstance(exc, PermissionError) else "unavailable"
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=code)], isError=True
            )

    class Endpoint:
        async def __call__(self, scope, receive, send):
            headers = Headers(scope=scope)
            if headers.getlist("host") != [host] or headers.getlist("origin") != [origin]:
                return await Response(status_code=403)(scope, receive, send)
            credentials = headers.getlist("authorization")
            status = 401
            if len(credentials) == 1:
                if oauth is not None:
                    status = oauth.status(credentials[0])
                elif credentials[0][:7].lower() == "bearer " and hmac.compare_digest(
                    credentials[0][7:].encode("latin-1"), auth
                ):
                    status = 200
            if status != 200:
                challenge = oauth.challenge() if oauth else "Bearer"
                if status == 403:
                    challenge += ', error="insufficient_scope"'
                return await Response(status_code=status, headers={"WWW-Authenticate": challenge})(
                    scope, receive, send
                )
            versions = headers.getlist("mcp-protocol-version")
            if (
                "mcp-session-id" in headers
                or len(versions) > 1
                or (versions and versions[0] not in SUPPORTED_PROTOCOL_VERSIONS)
            ):
                return await Response(status_code=400)(scope, receive, send)
            if scope["method"] != "POST":
                return await Response(status_code=405, headers={"Allow": "POST"})(
                    scope, receive, send
                )
            # Strip credentials before handing the transport to the protocol implementation.
            safe = [
                (k, v)
                for k, v in scope["headers"]
                if k.lower() not in (b"authorization", b"cookie", b"x-api-key")
            ]
            await manager.handle_request(scope | {"headers": safe}, receive, send)

    @asynccontextmanager
    async def lifespan(app):
        async with manager.run():
            yield

    routes = [Route("/mcp", Endpoint())]
    if oauth is not None:
        routes.extend(oauth.routes())
    app = Starlette(routes=routes, lifespan=lifespan)
    app.router.redirect_slashes = False
    return app


def tenant_gateway(*, policy, bindings, api_url, product, role, host, origin):
    """One isolated stateless MCP transport per operator-provisioned grant."""
    from mcp.server.auth.routes import build_resource_metadata_url, create_protected_resource_routes
    from pydantic import AnyHttpUrl

    if policy.audience != f"https://{host}/mcp" or policy.scope != f"{product}:{role}":
        raise ValueError("invalid tenant resource")
    if not bindings or len({kid for kid, _ in bindings.values()}) != len(bindings):
        raise ValueError("distinct upstream identities required")
    audience = AnyHttpUrl(policy.audience)

    class BoundResource:
        def __init__(self, grant):
            self.grant = grant
            self.scope = policy.scope
            self.audience = policy.audience

        def routes(self):
            return create_protected_resource_routes(
                audience, [AnyHttpUrl(policy.issuer)], scopes_supported=[policy.scope]
            )

        def challenge(self):
            return f'Bearer resource_metadata="{build_resource_metadata_url(audience)}"'

        def status(self, authorization):
            try:
                return 200 if policy.authorize(authorization) == self.grant else 403
            except PermissionError:
                return 401

    children = {}
    for grant, (kid, key) in bindings.items():
        if not kid or not key or grant.scope != policy.scope:
            raise ValueError("invalid binding")
        children[grant] = gateway(
            api_url=api_url,
            api_key=key,
            expected_key_id=kid,
            expected_organization=grant.organization,
            product=product,
            role=role,
            host=host,
            origin=origin,
            oauth=BoundResource(grant),
        )

    class Router:
        async def __call__(self, scope, receive, send):
            credentials = Headers(scope=scope).getlist("authorization")
            try:
                if len(credentials) != 1:
                    raise PermissionError
                child = children[policy.authorize(credentials[0])]
            except (KeyError, PermissionError):
                headers = {"WWW-Authenticate": BoundResource(None).challenge()}
                return await Response(status_code=401, headers=headers)(scope, receive, send)
            await child(scope, receive, send)

    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            for child in children.values():
                await stack.enter_async_context(child.router.lifespan_context(child))
            yield

    app = Starlette(
        routes=[Route("/mcp", Router()), *BoundResource(None).routes()], lifespan=lifespan
    )
    app.router.redirect_slashes = False
    return app


def main():
    port = int(os.getenv("AIS_MCP_PORT", "8791"))
    host = f"127.0.0.1:{port}"
    oauth = None
    if "AIS_MCP_ISSUER" in os.environ:
        from pathlib import Path

        from integrations.oauth import Resource

        oauth = Resource(
            os.environ["AIS_MCP_ISSUER"],
            "http://" + host + "/mcp",
            os.environ["AIS_MCP_SUBJECT"],
            os.environ["AIS_MCP_CLIENT_ID"],
            os.environ["AIS_MCP_PRODUCT"] + ":" + os.environ["AIS_MCP_ROLE"],
            Path(os.environ["AIS_MCP_PUBLIC_KEY_FILE"]).read_bytes(),
        )
    app = gateway(
        api_url=os.environ["AIS_API_URL"],
        api_key=os.environ["AIS_API_KEY"],
        token=os.getenv("AIS_MCP_TOKEN"),
        oauth=oauth,
        product=os.environ["AIS_MCP_PRODUCT"],
        role=os.environ["AIS_MCP_ROLE"],
        host=host,
        origin="http://" + host,
    )
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=port,
        proxy_headers=False,
        access_log=False,
        limit_concurrency=32,
    )


if __name__ == "__main__":
    main()
