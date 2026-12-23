from fractions import Fraction
from itertools import combinations

import pytest

from research.collective.check import context_cases, information, quorum, vote_counts


def test_thresholds_by_two_sets_and_withholding():
    for n in range(1, 9):
        for size in range(1, n + 1):
            sets = list(map(set, combinations(range(n), size)))
            for faults in range(n + 1):
                ok = all(len(x & y) > faults for x in sets for y in sets)
                available = any(s.isdisjoint(range(faults)) for s in sets)
                assert quorum(n, faults, size) == (ok, available)
    assert quorum(6, 2, 4) == (False, True)
    assert quorum(7, 2, 5) == (True, True)
    with pytest.raises(ValueError):
        quorum(0, 0, 0)


def test_same_pairwise_probabilities_different_majority():
    for triple, expected in [(0, 3), (1, 1)]:
        counts = vote_counts(triple)
        assert sum(counts.values()) == 100 and min(counts.values()) >= 0
        for i, j in combinations(range(3), 2):
            for a in range(2):
                for b in range(2):
                    cells = sum(c for v, c in counts.items() if v[i] == a and v[j] == b)
                    assert Fraction(cells, 100) == Fraction(1 if a else 9, 10) * Fraction(
                        1 if b else 9, 10
                    )
        assert sum(c for v, c in counts.items() if sum(v) >= 2) == expected


def test_xor_and_frontier():
    assert [information(k) for k in [(), (0,), (1,), (0, 1)]] == [0, 0, 0, 1]
    result = context_cases()
    assert result["minimal"] == result["graphs"] == 500
    assert 0 < result["last_k_sufficient"] < 500
