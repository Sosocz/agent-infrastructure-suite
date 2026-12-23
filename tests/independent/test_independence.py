from itertools import combinations
from random import Random

import pytest

from backend.engines.independence import analyze


def test_common_cause_with_incomplete_provenance():
    result = analyze(
        {"x": ["a"], "y": ["b", "other"], "z": ["x", "y"], "w": ["c"]},
        {"a": "A", "b": "A", "c": "B"},
        ["x", "y", "z", "w"],
        ["A"],
    )
    assert result["unknown"] == ["y", "z"]
    assert result["affected"] == ["x", "y", "z"]
    assert result["shared"] == {"A": ["x", "y", "z"]}
    assert result["selected"] == ["w"]
    assert result["lower"] == result["upper"] == 1


def test_all_ancestry_against_recursive_sets():
    rng = Random(344)
    for _ in range(500):
        sources = {str(i): str(i % 4) for i in range(6)}
        graph = {
            str(i): rng.sample([str(j) for j in range(i)], rng.randint(1, 3)) for i in range(6, 14)
        }

        def roots(x, sources=sources, graph=graph):
            if x in sources:
                return {sources[x]}
            return set().union(*(roots(p) for p in graph[x]))

        ids = list(graph)
        r = analyze(graph, sources, ids, ["0"])
        assert r["affected"] == sorted(x for x in ids if "0" in roots(x))
        ok = [x for x in ids if x not in r["affected"]]
        best = max(
            n
            for n in range(len(ok) + 1)
            if any(
                all(not (roots(x) & roots(y)) for x, y in combinations(group, 2))
                for group in combinations(ok, n)
            )
        )
        assert r["lower"] == r["upper"] == best


@pytest.mark.parametrize(
    "args",
    [
        ({"a": ["b"], "b": ["a"]}, {}, ["a"]),
        ({"a": 123}, {}, ["a"]),
        ({}, {"a": "x"}, ["a", "a"]),
        ({}, {}, []),
        ({"a": ["b"]}, {"a": "p"}, ["a"]),
        ({}, {"a": "x"}, ["a"], ["typo"]),
        ({}, {"a": "x"}, ["a"], False),
    ],
)
def test_bad_provenance(args):
    with pytest.raises(ValueError):
        analyze(*args)


def test_witness_bounds_against_exhaustive_subsets():
    from itertools import combinations
    from random import Random

    from backend.engines.independence import disjoint

    rng = Random(72)
    for _ in range(100):
        evidence = {str(i): set(rng.sample("abcdef", rng.randint(1, 3))) for i in range(8)}
        result = disjoint(evidence | {"missing": None})

        def feasible(keys, evidence=evidence):
            return all(not evidence[a] & evidence[b] for a, b in combinations(keys, 2))

        exact = max(n for n in range(9) if any(feasible(s) for s in combinations(evidence, n)))
        assert feasible(result["selected"])
        assert result["unknown"] == ["missing"]
        assert all(set(result["hitting_set"]) & v for v in evidence.values())
        assert result["lower"] == exact == result["upper"]
