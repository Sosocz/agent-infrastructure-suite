"""T38 public contracts, tenant separation and model boundaries."""

from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from uuid import uuid4

from ais_client import Client, mcp
from sqlalchemy import text

from tests.api.test_sdk_products import URL, transport  # noqa:F401

GRAPH = {
    "request_id": "case",
    "graph": {"a": ["x"], "b": ["x", "y"], "c": ["y"], "d": ["z"], "e": ["a", "u"]},
    "origins": {"x": "X", "y": "Y", "z": "Z"},
    "evidence": ["a", "b", "c", "d", "e"],
    "failed": ["Z"],
}
MODEL = {
    "request_id": "plan",
    "deadline": 3,
    "budget": 8,
    "tasks": {
        "a": {
            "parents": [],
            "options": {"x": {"duration": 2, "cost": 2}, "y": {"duration": 1, "cost": 3}},
        },
        "b": {"parents": ["a"], "options": {"x": {"duration": 2, "cost": 5}}},
    },
}


def test_analysis_independence(api):
    opts = {"modules": ("independence",)}
    saved = api("POST", "independence/analyze", GRAPH, **opts)
    result = saved["result"]
    assert result["selected"] == ["a", "c"] and result["unknown"] == ["e"]
    assert result["affected"] == ["d"] and result["shared"]["X"] == ["a", "b", "e"]
    assert result["lower"] == result["upper"] == 2
    path = "independence/" + saved["id"]
    assert api("GET", path, role="reader", **opts) == saved
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    api("GET", path, modules=("topology",), code=403)
    api("POST", "independence/analyze", GRAPH | {"failed": []}, code=409, **opts)
    api(
        "POST",
        "independence/analyze",
        GRAPH | {"request_id": "two", "graph": {"a": ["a"]}},
        code=422,
        **opts,
    )
    api("POST", "independence/analyze", GRAPH, role="agent", code=403, **opts)


def test_analysis_mcp_concurrent_retry(db, transport):  # noqa:F811
    from backend.core import issue

    org = uuid4().hex
    _, key = issue(org, "manager", ["independence"])
    with Client(URL, key, transport=transport) as c:
        assert {t["name"] for t in mcp.describe(c)} == {
            "ais_independence_analyze",
            "ais_independence_result",
            "ais_independence_qualify_quorum",
        }

        def call(_):
            return mcp.call_tool(c, "ais_independence_analyze", GRAPH)["structuredContent"]

        with ThreadPoolExecutor(8) as pool:
            replies = list(pool.map(call, range(8)))
    assert replies == [replies[0]] * 8
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :o,true)"), {"o": org})
        assert (
            conn.scalar(
                text("SELECT sum(count) FROM usage_counters WHERE org=:o AND module='*'"),
                {"o": org},
            )
            == 1
        )


def test_topology(api, monkeypatch):
    from backend.modules import analysis

    opts = {"modules": ("topology",)}
    with monkeypatch.context() as m:

        def unavailable(**spec):
            raise ModuleNotFoundError("test")

        m.setattr(analysis, "solve", unavailable)
        assert (
            api("POST", "topology/solve", MODEL, code=503, **opts)["detail"] == "solver_unavailable"
        )
    if not find_spec("ortools"):
        api("POST", "topology/solve", MODEL, code=503, **opts)
        return
    plan = api("POST", "topology/solve", MODEL, **opts)
    data = plan["result"]
    assert (data["status"], data["total_cost"], data["makespan"]) == ("optimal", 8, 3)
    assert data["probabilities"] is None
    assert data["schedule"]["a"]["agent"] == "y"
    path = "topology/" + plan["id"]
    assert api("GET", path, **opts) == plan
    api("GET", path, tenant=uuid4().hex, code=404, **opts)
    assert (
        api("POST", "topology/solve", MODEL | {"budget": 7, "request_id": "short"}, **opts)[
            "result"
        ]["status"]
        == "infeasible"
    )


def test_every_analysis_answer_says_it_authorizes_nothing(api, db):
    """Also true for results stored before the marker existed."""
    opts = {"modules": ("independence",)}
    saved = api("POST", "independence/analyze", GRAPH, **opts)
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:o,true)"), {"o": api.org})
        stored = conn.execute(
            text("SELECT body FROM resources WHERE org=:o AND kind='independence' AND id=:i"),
            {"o": api.org, "i": saved["id"]},
        ).scalar_one()
    assert "can_execute" not in stored
    replay = api("POST", "independence/analyze", GRAPH, **opts)
    assert saved == replay == api("GET", f"independence/{saved['id']}", **opts)
    assert saved["can_execute"] is False
