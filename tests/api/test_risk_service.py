from uuid import uuid4

import pytest
from ais_client import APIError, Client, mcp

from tests.api.test_sdk_products import URL, transport  # noqa:F401


def test_risk_product(db, transport):  # noqa:F811
    pytest.importorskip("ortools")
    from backend.core import issue

    _, key = issue(uuid4().hex, "manager", ["topology"])
    _, other = issue(uuid4().hex, "manager", ["topology"])
    data = {
        "request_id": "case",
        "graph": {"a": [], "gate": ["a"], "b": ["gate"]},
        "sources": ["a"],
        "effects": ["b"],
        "risks": {"gate": 71},
    }
    with (
        Client(URL, key, transport=transport) as c,
        Client(URL, other, transport=transport) as foreign,
    ):
        assert "ais_topology_fixed_risk" in {r["name"] for r in mcp.describe(c)}
        saved = mcp.call_tool(c, "ais_topology_fixed_risk", data)["structuredContent"]
        assert saved["result"]["worst_open_path_ppm"] == 71
        assert saved == c.fixed_risk(data) == c.topology_result(saved["id"])
        with pytest.raises(APIError, match="404"):
            foreign.topology_result(saved["id"])
        with pytest.raises(APIError, match="409"):
            c.fixed_risk(data | {"risks": {}})
        with pytest.raises(APIError, match="422"):
            c.fixed_risk(
                data | {"graph": {"a": ["b"], "b": ["a"]}, "risks": {}, "request_id": "loop"}
            )
