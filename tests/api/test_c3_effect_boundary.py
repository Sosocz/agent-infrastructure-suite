"""One simulated actuator, real Verify observer/manager and real PostgreSQL trace."""

from hashlib import sha256
from uuid import uuid4

import pytest
from ais_client import Client, mcp

from backend.engines.topology import fixed_risk
from tests.api.test_sdk_products import URL, transport  # noqa:F401


def test_changed_revision_blocks_and_lost_ack_requires_reconciliation(transport):  # noqa:F811
    pytest.importorskip("ortools")
    from backend.core import issue

    graph = {"input": [], "guard": ["input"], "output": ["guard"]}
    current = fixed_risk(graph, ["input"], ["output"], {"guard": 200})["revision"]
    previous = fixed_risk(graph, ["input"], ["output"], {"guard": 100})["revision"]
    binding = sha256(("apply:demo:" + current).encode()).hexdigest()
    org = uuid4().hex
    _, producer = issue(org, "manager", ["verify"])
    observer_id, credential = issue(org, "observer", ["verify"])
    ledger = {}

    def actuator(revision, key):
        if revision != current:
            return "revision_changed"
        if key in ledger:
            return ledger[key]
        ledger[key] = "applied"
        raise TimeoutError("simulated lost response after effect")

    with (
        Client(URL, producer, transport=transport) as manager,
        Client(URL, credential, transport=transport) as observer,
    ):
        job = manager.verify.prepare(
            {
                "request_id": "case",
                "revision": "r1",
                "observer": observer_id,
                "artifacts": {"apply": binding},
                "criterion_sha256": binding,
            }
        )

        def observe(seq, kind, **extra):
            reply = mcp.call_tool(
                observer,
                "ais_verify_runtime_observe",
                {
                    "job_id": job["id"],
                    "fact": {
                        "scope": job["scope"],
                        "item": "apply",
                        "seq": seq,
                        "at_ms": seq,
                        "binding_sha256": binding,
                        "kind": kind,
                        **extra,
                    },
                },
            )
            assert not reply["isError"]
            return reply["structuredContent"]

        assert actuator(previous, "A") == "revision_changed" and ledger == {}
        observe(1, "approval_observed", expires_ms=10)
        dispatch = observe(2, "dispatched")
        with pytest.raises(TimeoutError):
            actuator(current, "A")
        assert observe(3, "timeout")["effect"] == "UNKNOWN"
        assert observe(2, "dispatched") == dispatch
        assert ledger == {"A": "applied"}
        assert observe(4, ledger["A"])["effect"] == "APPLIED"
        assert actuator(current, "A") == "applied"
