from fractions import Fraction
from itertools import combinations
from random import Random

import pytest

from research.v2.provenance import disjoint, joint_bounds, trace


def test_transitive_alias_missing_and_shared_observer():
    graph = {
        "a": ["copy"],
        "copy": ["A"],
        "ab": ["A", "B"],
        "b": ["B"],
        "c": ["C"],
        "ac": ["copy", "C"],
        "unknown": ["deleted", "A"],
        "dup": ["alias"],
    }
    origins = {"A": "source1", "alias": "source1", "B": "source2", "C": "source3"}
    evidence = trace(graph, origins, ["a", "ab", "b", "c", "ac", "dup", "unknown"])
    answer = disjoint(evidence)
    assert answer["selected"] == ["a", "b", "c"]
    assert answer["lower"] == answer["upper"] == 3
    assert answer["unknown"] == ["unknown"]
    graph["a"].append("observer")
    graph["b"].append("observer")
    traces = trace(graph, {**origins, "observer": "reviewer"}, ["a", "b"])
    assert disjoint(traces)["upper"] == 1
    with pytest.raises(ValueError):
        trace({"a": ["b"], "b": ["a"]}, {}, ["a"])
    with pytest.raises(ValueError):
        trace({"a": []}, {"a": "x"}, ["a"])
    with pytest.raises(ValueError):
        disjoint({"x": set()})
    assert disjoint({"x": None})["unknown"] == ["x"]


def test_selected_certificate_and_bound_against_independent_enumeration():
    rand = Random(7272026)
    for _ in range(1500):
        evidence = {
            str(i): set(rand.sample(list("abcdefgh"), rand.randint(1, 4)))
            for i in range(rand.randrange(11))
        }
        optimum = max(
            k
            for k in range(len(evidence) + 1)
            if any(
                sum(map(len, subset)) == len(set().union(*subset))
                for subset in combinations(evidence.values(), k)
            )
        )
        for limit in (1, 4096):
            result = disjoint(evidence, limit)
            assert result["lower"] <= optimum <= result["upper"]
            if result["optimal"] or limit == 4096:
                assert result["lower"] == result["upper"] == optimum
            chosen = [evidence[x] for x in result["selected"]]
            assert len(chosen) == result["lower"]
            assert sum(map(len, chosen)) == len(set().union(*chosen))


def test_connected_components_and_greedy_are_not_exact():
    assert disjoint({"a": {"1"}, "b": {"1", "2"}, "c": {"2"}})["lower"] == 2
    edges = {"a": {"x", "y"}, "b": {"x", "u"}, "c": {"y", "v"}}
    stopped = disjoint(edges, 1)
    assert stopped["lower"] == 1 and not stopped["optimal"]
    assert disjoint(edges)["selected"] == ["b", "c"]


def test_frechet_bounds_are_attainable_without_independence():
    p = Fraction(99, 100)
    assert joint_bounds([p] * 100) == (0, p)
    assert joint_bounds([p, p]) == (Fraction(98, 100), p)
    assert joint_bounds([Fraction(0), p]) == (0, 0)
    # Construct two joint laws with exactly the same marginals.
    for failed in ([{i} for i in range(100)], [{0}] * 100):
        assert all(Fraction(100 - len(s), 100) == p for s in failed)
        assert Fraction(100 - len(set.union(*failed)), 100) in joint_bounds([p] * 100)
    for bad in [[], [True], [0.99], [Fraction(2)]]:
        with pytest.raises(ValueError):
            joint_bounds(bad)
