"""Exercise each restricted gateway against the local API and test database."""

import asyncio
import secrets
from contextlib import ExitStack
from uuid import uuid4

import httpx
import pytest

pytest.importorskip("mcp")
pytest.importorskip("ortools")
from tests.api.test_remote import GRAPH, ClientSession, bridge, local_server, streamable_http_client

PROFILES = {
    "sync": "ais_sync_create_workspace",
    "transfers": "ais_validate_transfer",
    "audit": "ais_audit_prepare",
    "verify": "ais_verify_prepare",
    "topology": "ais_topology_fixed_risk",
    "independence": "ais_independence_analyze",
}


@pytest.mark.parametrize("product", PROFILES)
def test_product_gateway(db, product):
    from backend.core import issue, revoke

    org = uuid4().hex
    with ExitStack() as stack:

        def credential(role):
            kid, key = issue(org, role, [product])
            stack.callback(revoke, kid)
            return kid, key

        _, key = credential("manager")
        run_profile(stack.enter_context(local_server()), product, key, credential)


def profile_arguments(product, credential):
    manifest = {
        "criterion_sha256": "a" * 64,
        "revision": "r1",
        "artifacts": {"a": "b" * 64, "b": "a" * 64},
    }
    return {
        "sync": lambda: {"request_id": "run", "members": [credential("agent")[0]]},
        "transfers": lambda: {"manifest": {"goal": "demo", "dependencies": {"a": []}}},
        "verify": lambda: dict(request_id="run", observer=credential("observer")[0], **manifest),
        "audit": lambda: {
            "request_id": "run",
            "observer": credential("observer")[0],
            "consent": True,
            "minimum_coverage": "0.5",
            "risk_limit": "0.05",
            "campaign": manifest | {"family": "f", "budget": "0.05"},
        },
        "topology": lambda: {
            "request_id": "case",
            "graph": {"a": [], "gate": ["a"], "b": ["gate"]},
            "sources": ["a"],
            "effects": ["b"],
            "risks": {"gate": 71},
        },
        "independence": lambda: GRAPH,
    }[product]()


def run_profile(base, product, key, credential):
    token = secrets.token_urlsafe(32)
    with ExitStack() as stack:
        args = profile_arguments(product, credential)
        origin = stack.enter_context(
            bridge(api_url=base, api_key=key, token=token, role="manager", product=product)
        )

        async def check():
            auth = {"Origin": origin, "Authorization": "Bearer " + token}
            async with (
                httpx.AsyncClient(headers=auth, trust_env=False) as c,
                streamable_http_client(origin + "/mcp", http_client=c) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                names = {tool.name for tool in (await session.list_tools()).tools}
                assert names.intersection(PROFILES.values()) == {PROFILES[product]}
                if product == "audit":
                    assert "ais_audit_pulse_record_verified_outcome" not in names
                    session_result = await session.call_tool(
                        "ais_audit_pulse_register_session",
                        {
                            "request_id": "cohort",
                            "model_revision": "model1",
                            "capability": "arithmetic",
                            "protocol_sha256": "d" * 64,
                            "observer": args["observer"],
                            "target_ppm": 800000,
                            "ttl_seconds": 60,
                            "items": {"one": 5},
                        },
                    )
                    assert not session_result.isError
                    measured = await session.call_tool(
                        "ais_audit_pulse_capability_status",
                        {"session_id": session_result.structuredContent["id"]},
                    )
                    assert measured.structuredContent["cohort_target"] == "indeterminate"
                    assert "ais_audit_reevaluation_plan" in names
                    plan = await session.call_tool(
                        "ais_audit_reevaluation_plan",
                        {
                            "request_id": "plan",
                            "cap_ppm": 200000,
                            "strata": {
                                "new": {
                                    "mass_ppm": 1000000,
                                    "fresh_target_ppm": 100000,
                                    "cost_micros": 4,
                                }
                            },
                        },
                    )
                    assert not plan.isError
                    assert plan.structuredContent["result"]["selected"] == ["new"]
                    assert plan.structuredContent["result"]["authorizes_action"] is False
                result = await session.call_tool(PROFILES[product], args)
                return result

        result = asyncio.run(check())
        assert not result.isError, result.content
        return result.structuredContent
