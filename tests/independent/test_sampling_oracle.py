"""T09. Independent reference from ordered binary draws. No project reference code."""

from fractions import Fraction
from itertools import product
from math import comb, prod

import pytest

from backend.engines import audit


def likelihood(n, m, t, k):
    # Probability of one particular ordered path for a fixed number of defects.
    return Fraction(comb(n - t, m - k), comb(n, m)) if k <= m <= n - t + k else Fraction(0)


def oracle(n, maximum, alpha, t, k, prior):
    if k > maximum:
        return "refuted"
    if n - t + k <= maximum:
        return "proved"
    # Sequential predictive probability of the same path under a Polya urn.
    red, blue = prior
    predictive = Fraction(
        prod(range(red, red + k)) * prod(range(blue, blue + t - k)),
        prod(range(red + blue, red + blue + t)),
    )
    return (
        "certified"
        if all(likelihood(n, m, t, k) <= alpha * predictive for m in range(maximum + 1, n + 1))
        else "continue"
    )


@pytest.mark.parametrize("prior", [(1, 1), (1, 30), (10, 1), (7, 8)])
def test_exact_state_and_minimal_plan_against_ordered_paths(prior):
    for n in range(1, 16):
        for maximum in range(n):
            for alpha in (Fraction(1, 20), Fraction(1, 5)):
                first = {}
                for t in range(n + 1):
                    for k in range(t + 1):
                        expected = oracle(n, maximum, alpha, t, k, prior)
                        assert audit.ppr_certifies(n, maximum, alpha, t, k, prior) == expected
                        if k <= 3 and expected in {"proved", "certified"}:
                            first.setdefault(k, t)
                assert audit.checks_needed(n, maximum, alpha, prior=prior) == first


def test_false_certification_risk_at_any_stopping_time():
    alpha = Fraction(1, 5)
    n = 11
    for limit in (2, 4, 7):
        wrong = [0] * (n + 1)
        crossing = {
            (t, k): audit.ppr_certifies(n, limit, alpha, t, k, (1, 12)) == "certified"
            for t in range(n + 1)
            for k in range(t + 1)
        }
        for path in product((0, 1), repeat=n):
            m = sum(path)
            if m > limit and any(crossing[t, sum(path[:t])] for t in range(n + 1)):
                wrong[m] += 1
        assert all(Fraction(wrong[m], comb(n, m)) <= alpha for m in range(limit + 1, n + 1))


@pytest.mark.parametrize(("checked", "defects"), [(True, 0), (2, False), (1.2, 0), (2, 0.5)])
def test_audit_counts_must_be_integers(checked, defects):
    with pytest.raises(ValueError):
        audit.ppr_certifies(10, 1, "0.05", checked, defects)


def test_validate_builds_critical_membership_once():
    from backend.sampling import validate

    class Critical(list):
        reads = 0

        def __iter__(self):
            self.reads += 1
            return super().__iter__()

    critical = Critical(["1", "2"])
    assert validate({str(i): 1 for i in range(500)}, critical, "0.5") is None
    assert critical.reads == 1


def test_plan_does_not_visit_every_prefix(monkeypatch):
    calls = []
    original = audit.ppr_certifies

    def counted(*args, **kwargs):
        calls.append(args[3])
        return original(*args, **kwargs)

    monkeypatch.setattr(audit, "ppr_certifies", counted)
    table = audit.checks_needed(1000, 3, "0.05")
    assert table[3] == 1000
    assert len(calls) <= 50


def test_large_prior_small_sample_never_expands_a_million_term_factorial(monkeypatch):
    original = audit.comb

    def bounded(n, k):
        assert min(k, n - k) < 1000
        return original(n, k)

    monkeypatch.setattr(audit, "comb", bounded)
    assert audit.ppr_certifies(100, 5, "0.05", 2, 1, (1000000, 1000000)) == "continue"
