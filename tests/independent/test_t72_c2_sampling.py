"""T72-C2. Exact finite populations, fixed labels, arbitrary stopping and missing verdicts."""

from collections import Counter
from fractions import Fraction
from functools import lru_cache
from itertools import permutations, product
from math import factorial

import pytest

from backend import sampling
from tests.independent.test_sampling_oracle import oracle

# (members, tolerated defects, risk). At (1,25), 2 clean observations in a group
# of 4 with tolerance 1 give equality: (1/6) / (25/27) = 9/50, exactly.
CASES = (
    ((("abcd", 1, "0.18"), ("ef", 0, "0.02")), (1, 25), "0.8"),
    ((("ab", 0, "0.1"), ("cd", 1, "0.01"), ("e", 0, "0.02")), (1, 1), "0.6"),
    ((("a", 0, "0.000000001"), ("bcd", 2, "0.199999999")), (10**6, 1), "0.5"),
)
reference = lru_cache(maxsize=2048)(oracle)


def joint(states):
    if any(s == "refuted" for s in states):
        return "refuted"
    if all(s == "proved" for s in states):
        return "proved"
    return "certified" if all(s in {"proved", "certified"} for s in states) else "continue"


def enumerate_risk(groups, prior, minimum, patch):
    names = [ids for ids, _, _ in groups]
    items = "".join(names)
    weights = dict.fromkeys("z" + items, 1)
    body = {
        "items": weights,
        "critical": ["z"],
        "contract": {
            "minimum_coverage": minimum,
            "certification": {"risk_limit": "0.2", "prior": list(prior)},
        },
        "audit": {"seed_digest": "0" * 64},
        "strata": {
            ids: {"items": list(reversed(ids)), "tolerance": tol, "risk": alpha}
            for ids, tol, alpha in groups
        },
    }
    limits = {ids: Fraction(alpha) for ids, _, alpha in groups}
    limits["joint"] = sum(limits.values())
    assert limits["joint"] <= Fraction(1, 5)
    assert sum(tol for _, tol, _ in groups) <= sampling.tolerance(body)
    assert sampling.population(body) == sorted(items)
    max_risk = dict.fromkeys(limits, Fraction(0))
    totals = Counter()
    paths = 0
    patch.setattr(sampling, "order", lambda _: sequence)
    # Label assignments having the same counts in each stratum are equivalent
    # under relabeling. Enumerate *all* permutations for each count vector.
    for counts in product(*(range(len(ids) + 1) for ids in names)):
        fixed_bad = set("".join(ids[:k] for ids, k in zip(names, counts, strict=True)))
        false = {ids for ids, tol, _ in groups if len(fixed_bad.intersection(ids)) > tol}
        crossed = Counter()
        for sequence in permutations(items):
            paths += 1
            ever = set()
            prefix = set()
            for step in range(len(items) + 1):
                # Later observations, even failures, must not jump over a missing item.
                known = set(items)
                if step != len(items):
                    known.remove(sequence[step])
                cov = {
                    "missing": (weights.keys() - known) | fixed_bad,
                    "failed_items": fixed_bad & known,
                    "impossible_items": [],
                    "conflicts": [],
                }
                report = sampling.state(body, cov)
                assert report["checked"] == step
                assert report["defects"] == len(fixed_bad & prefix)
                expected = []
                for ids, tol, _ in groups:
                    part = prefix.intersection(ids)
                    t, k = len(part), len(part & fixed_bad)
                    state = reference(len(ids), tol, limits[ids], t, k, prior)
                    sub = report["strata"][ids]
                    assert (sub["state"], sub["checked"], sub["defects"]) == (state, t, k)
                    expected.append(state)
                    if state == "certified" and ids in false:
                        ever.add(ids)
                verdict = joint(expected)
                assert report["state"] == verdict
                assert (
                    report["guarantee"]
                    == {
                        "proved": "exact",
                        "refuted": "exact",
                        "continue": None,
                        "certified": "statistical",
                    }[verdict]
                )
                if verdict == "proved":
                    assert not false
                if verdict == "certified" and false:
                    ever.add("joint")
                totals[verdict] += 1
                if step < len(items):
                    prefix.add(sequence[step])
            crossed.update(ever)
        for key, limit in limits.items():
            p = Fraction(crossed[key], factorial(len(items)))
            assert p <= limit
            max_risk[key] = max(p, max_risk[key])
    return {
        "paths": paths,
        "prefixes": dict(totals),
        "risk": {k: str(v) for k, v in max_risk.items()},
    }


@pytest.mark.parametrize("groups,prior,minimum", CASES)
def test_all_stratified_prefixes(groups, prior, minimum, monkeypatch):
    result = enumerate_risk(groups, prior, minimum, monkeypatch)
    assert {"refuted", "continue", "proved"} <= result["prefixes"].keys()
    if prior == (1, 25):
        assert result["risk"]["abcd"] == "1/6"
        assert 0 < Fraction(result["risk"]["joint"]) < Fraction(1, 6)
        assert result["prefixes"]["certified"] > 0
