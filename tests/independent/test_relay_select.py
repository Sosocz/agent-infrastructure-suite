from itertools import combinations
from random import Random

import pytest

from integrations.transfer.evidence import select


def test_selection_against_subsets():
    pytest.importorskip("ortools")
    rng = Random(6215)
    keys = list("abcdefg")
    for _ in range(90):
        costs = {k: rng.randint(0, 8) for k in keys}
        weights = {g: rng.randint(1, 8) for g in "xyz"}
        alternatives = {
            g: [set(rng.sample(keys, rng.randint(1, 3))) for _ in range(2)] for g in weights
        }
        budget = rng.randint(8, 25)
        best = (0, -999)
        for size in range(1, 8):
            for subset in combinations(keys, size):
                cost = sum(costs[k] for k in subset)
                if "a" in subset and cost <= budget:
                    score = sum(
                        weights[g]
                        for g in weights
                        if any(s.issubset(subset) for s in alternatives[g])
                    )
                    best = max(best, (score, -cost))
        result = select(costs, weights, alternatives, ["a"], budget)
        assert (result["weight"], -result["bytes"]) == best
        assert result["status"] == "optimal"
