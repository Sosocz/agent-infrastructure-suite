"""An official native client without Origin is refused by the private profile."""

import asyncio
import secrets
from uuid import uuid4

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from demos.loopback import local_server
from tests.api.test_remote import bridge


def test_official_client_without_origin_is_explicitly_refused(db):
    from backend.core import issue, revoke

    kid, key = issue(uuid4().hex, "manager", ["verify"])
    token = secrets.token_urlsafe(32)
    try:
        with (
            local_server() as base,
            bridge(
                api_url=base, api_key=key, token=token, product="verify", role="manager"
            ) as origin,
        ):

            async def connect():
                async with (
                    httpx.AsyncClient(
                        headers={"Authorization": "Bearer " + token}, trust_env=False
                    ) as http,
                    streamable_http_client(origin + "/mcp", http_client=http) as (read, write, _),
                    ClientSession(read, write) as session,
                ):
                    await session.initialize()

            with pytest.raises(ExceptionGroup) as raised:
                asyncio.run(connect())

            def leaves(error):
                if isinstance(error, BaseExceptionGroup):
                    return [e for child in error.exceptions for e in leaves(child)]
                return [error]

            assert any(
                isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 403
                for e in leaves(raised.value)
            )
    finally:
        revoke(kid)
