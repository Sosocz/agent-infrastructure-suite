"""Regression cases for incomplete field captures and exact audit-cost estimates."""
import itertools
import json
from fractions import Fraction
from importlib import import_module

import pytest

from research.commercial.exp2 import measure

audit_law = import_module("research.commercial.audit-cost.exact").law


def test_partial_review_never_scores_as_rejection(tmp_path):
    private = tmp_path / "private"
    private.mkdir()
    ids = {f"t{i:02}": {} for i in range(40)}
    for name in ("truth", "bounds"):
        (private / (name + ".json")).write_text(json.dumps(ids))
    for i, tid in enumerate(ids):
        folder = tmp_path / "out" / f"b{i // 10}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / (tid + ".json")).write_text("{}")
    review = tmp_path / "review.json"
    review.write_text(json.dumps({"t00": "correct"}))
    with pytest.raises(ValueError, match="review per task"):
        measure.main(tmp_path, review)
    (folder / (tid + ".json")).rename(folder / "unavailable")
    with pytest.raises(ValueError, match="capture incomplete"):
        measure.main(tmp_path)


def test_fixed_look_exact_cost_matches_full_enumeration():
    n, tolerance, look = 10, 4, 4
    for bad in range(n+1):
        outcomes = []
        for positions in itertools.combinations(range(n), bad):
            k = 0
            for t in range(1, n+1):
                k += t-1 in positions
                if k > tolerance or t-k >= n-tolerance or (t == look and k == 0):
                    outcomes.append((t, k <= tolerance and bad > tolerance))
                    break
        reads, risk = audit_law(n, bad, tolerance, look, 0, "classic")
        assert reads == Fraction(sum(t for t, _ in outcomes), len(outcomes))
        assert risk == Fraction(sum(v for _, v in outcomes), len(outcomes))
