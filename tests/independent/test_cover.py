from itertools import combinations
from random import Random

from backend.engines.independence import analyze, disjoint


def test_hub_witness_and_missing_nodes():
    proofs = {str(i): {"hub", str(i)} for i in range(20)}
    result = disjoint(proofs)
    assert result["cardinality_bound"] == 10
    assert result["hitting_set"] == ["hub"]
    assert result["optimal"] and result["upper"] == 1
    unavailable = analyze({"b": ["unknown", "x"]}, {"x": "X"}, ["b", "x"], ["X"])
    assert unavailable["hitting_set"] == [] and unavailable["upper"] == 0


def test_triangle_gap_and_deterministic_witness():
    # Two triangles require four hits but allow only two packed proofs.
    edges = list(combinations("xyz", 2)) + list(combinations("abc", 2))
    proofs = {str(i): set(edges[i % 6]) for i in range(24)}
    result = disjoint(proofs)
    assert result == disjoint(dict(reversed(list(proofs.items()))))
    assert result["method"] == "mask_dp"
    assert result["lower"] == result["upper"] == 2
    assert len(result["hitting_set"]) == 4


def test_witness_against_literal_greedy_and_oracle():
    rng = Random(556)
    for _ in range(250):
        proofs = {str(i): set(rng.sample(list("abcdefghij"), rng.randint(1, 5))) for i in range(23)}
        pending = list(proofs.values())
        expected = []
        while pending:
            label = min(set.union(*pending), key=lambda x: (-sum(x in s for s in pending), x))
            expected.append(label)
            pending = [s for s in pending if label not in s]
        result = disjoint(proofs)
        assert result["hitting_set"] == expected
        assert all(set(expected) & s for s in proofs.values())
        chosen = [proofs[i] for i in result["selected"]]
        assert all(x.isdisjoint(y) for x, y in combinations(chosen, 2))
        assert result["lower"] == len(chosen) == result["upper"] <= len(expected)


def test_disjoint_origin_components_close_large_global_gap():
    evidence = {}
    for i in range(20):
        x, y, z, w = (f"{i}:{name}" for name in "xyzw")
        evidence.update({f"{i}:a": {x, y}, f"{i}:b": {x, z}, f"{i}:c": {y, w}})
    report = disjoint(evidence)
    assert report["method"] == "components"
    assert report["lower"] == report["upper"] == 40
    assert report["optimal"]
    assert report == disjoint(dict(reversed(list(evidence.items()))))
