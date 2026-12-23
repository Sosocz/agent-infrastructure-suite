from itertools import combinations
from random import Random

import pytest

from research.collective.control_cut import Gate, placement


def paths(graph, end):
    return [p + [end] for parent in graph[end] for p in paths(graph, parent)] or [[end]]


def test_cut_against_all_subsets_and_paths():
    pytest.importorskip("ortools")
    rng = Random(2602)
    for _ in range(90):
        n = rng.randint(3, 8)
        graph = {str(i): [str(j) for j in range(i) if rng.random() < 0.4] for i in range(n)}
        gates = {
            k: Gate(rng.randrange(8), rng.randrange(6), rng.randrange(7))
            for k in graph
            if rng.random() < 0.8
        }
        effects = {str(n - 1)}
        sources = {"0", "1"}
        routes = paths(graph, str(n - 1))
        exposed = [p[p.index(s) :] for p in routes for s in sources if s in p]
        for risk, delay in [(None, None), (rng.randrange(12), rng.randrange(10))]:
            best = None
            for size in range(len(gates) + 1):
                for candidate in combinations(gates, size):
                    cut = set(candidate)
                    if any(cut.isdisjoint(p) for p in exposed):
                        continue
                    if risk is not None and sum(gates[k].risk_ppm for k in cut) > risk:
                        continue
                    latency = max(
                        sum(gates[k].delay_ms for k in cut.intersection(p)) for p in routes
                    )
                    if delay is not None and latency > delay:
                        continue
                    cost = sum(gates[k].cost for k in cut)
                    best = cost if best is None else min(best, cost)
            result = placement(graph, sources, effects, gates, risk_limit=risk, latency_limit=delay)
            assert result.get("cost") == best
            assert result["status"] == ("infeasible" if best is None else "optimal")


def test_revision_and_uncovered_route():
    pytest.importorskip("ortools")
    graph = {"source": [], "review": ["source"], "effect": ["review"]}
    old = placement(graph, {"source"}, {"effect"}, {"review": Gate(1, 5, 8)})
    for kwargs in ({"cost_limit": 0}, {"latency_limit": 7}, {"risk_limit": 4}):
        limited = placement(graph, {"source"}, {"effect"}, {"review": Gate(1, 5, 8)}, **kwargs)
        assert limited["status"] == "infeasible"
    graph["effect"].append("source")
    new = placement(graph, {"source"}, {"effect"}, {"review": Gate(1, 5, 8)})
    assert old["gates"] == ["review"]
    assert new["revision"] != old["revision"] and new["status"] == "infeasible"


def test_static_union_can_invent_a_dynamic_route():
    pytest.importorskip("ortools")
    first = {"s": [], "a": ["s"], "t": []}
    second = {"s": [], "a": [], "t": ["a"]}
    union = {"s": [], "a": ["s"], "t": ["a"]}
    assert all(placement(g, {"s"}, {"t"}, {})["cost"] == 0 for g in (first, second))
    assert placement(union, {"s"}, {"t"}, {})["status"] == "infeasible"
