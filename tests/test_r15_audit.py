"""R15 experimental audit engine against oracles that do not use its closed form.

- Bayes by brute force: prior x likelihood over every defect count, then prior / posterior.
- Exact risk: Markov chain of the audit, rational arithmetic, every false-claim count.
- Monte Carlo on real shuffled populations, with the committed SHA-256 order.
"""

import random
from fractions import Fraction as F
from math import comb

from backend.engines.audit import (
    _beta,
    _f,
    audit_order,
    audit_state,
    checks_needed,
    operating_characteristics,
    peeking_certifies,
    plan,
    ppr_certifies,
)

ALPHA = F(1, 20)


def brute_ratio(n, t, k, m, a, b):
    prior = {x: comb(n, x) * _beta(x + a, n - x + b) / _beta(a, b) for x in range(n + 1)}
    like = {x: F(comb(x, k) * comb(n - x, t - k), comb(n, t)) for x in range(n + 1)}
    post = prior[m] * like[m] / sum(prior[x] * like[x] for x in prior)
    return prior[m] / post


def test_closed_form_equals_brute_force_bayes():
    for a, b in ((1, 1), (1, 7), (3, 2)):
        for n in range(2, 9):
            for t in range(n + 1):
                for k in range(t + 1):
                    scale = comb(n, t) * comb(t, k) * _beta(k + a, t - k + b) / _beta(a, b)
                    for m in range(k, n - (t - k) + 1):
                        assert scale / _f(n, t, k, m) == brute_ratio(n, t, k, m, a, b)


def test_exact_risk_never_exceeds_the_limit():
    for n in (12, 25, 40):
        for m0 in (0, 1, 3):
            for prior in ((1, 1), (1, 20)):
                rule = lambda t, k: ppr_certifies(n, m0, ALPHA, t, k, prior)  # noqa: B023
                for m in range(m0 + 1, n + 1):
                    oc = operating_characteristics(n, m, rule)
                    assert oc["certified"] <= ALPHA
                    assert oc["certified"] + oc["refuted"] + oc["escalated"] + oc["proved"] == 1
                    assert oc["proved"] == 0  # a false claim is never proved
                for m in range(m0 + 1):
                    assert operating_characteristics(n, m, rule)["refuted"] == 0


def test_repeated_fixed_size_test_breaks_the_limit():
    n, m0 = 100, 2
    risk = operating_characteristics(n, m0 + 1, lambda t, k: peeking_certifies(n, m0, ALPHA, t, k))
    assert risk["certified"] > ALPHA


def test_hypergeom_tail_matches_direct_integer_sum():
    from backend.engines.audit import hypergeom_cdf

    for n in (1, 7, 16, 25):
        for bad in range(n + 1):
            for draws in range(n + 1):
                total = comb(n, draws)
                cumulative = 0
                for k in range(draws + 1):
                    cumulative += comb(bad, k) * comb(n - bad, draws - k)
                    assert hypergeom_cdf(n, bad, draws, k) == F(cumulative, total)


def test_monte_carlo_with_committed_order():
    rng = random.Random(15)
    n, m0, wrong, runs = 300, 3, 0, 400
    for run in range(runs):
        items = [f"x{i}" for i in range(n)]
        defects = set(rng.sample(items, m0 + 1))  # claim "at most 3" is false
        order = audit_order(items, run.to_bytes(4, "big") * 4)
        outcomes = []
        for item in order:
            outcomes.append(item in defects)
            state = audit_state(n, m0, ALPHA, outcomes)["state"]
            if state != "continue":
                wrong += state == "certified"
                break
    assert wrong / runs <= 0.05 + 3 * (0.05 * 0.95 / runs) ** 0.5


def test_states_and_plan():
    assert audit_state(50, 2, ALPHA, [True, True, True])["state"] == "refuted"
    proved = audit_state(10, 2, ALPHA, [False] * 8)
    assert proved["state"] == "proved" and proved["guarantee"] == "exact"
    table = checks_needed(1000, 10, ALPHA)
    assert table[0] < table[1] < table[2]
    result = plan(400, 4, "0.05", 1_000, assumed_defects=1)
    assert result["guarantee"] == "statistical" and result["exhaustive"]["checks"] == 400
    assert result["exhaustive"]["guarantee"] == "exact"
    assert 0 < result["expected_checks"] <= 400
    assert audit_order(["a", "b", "c"], b"s" * 16) == audit_order(["c", "a", "b"], b"s" * 16)


def test_r3_alpha_spending_rule_is_valid_and_conservative():
    from itertools import combinations

    from backend.engines.audit import spending_certifies

    for n in (6, 9):
        for m0 in (0, 1, 2):
            rule = lambda t, k: spending_certifies(n, m0, ALPHA, t, k)  # noqa: B023
            for m in range(m0 + 1, n + 1):
                exact = operating_characteristics(n, m, rule)["certified"]
                assert exact <= ALPHA
                # Brute force over every arrangement of the m defects, no Markov chain.
                crossed = 0
                for positions in combinations(range(n), m):
                    k = 0
                    for t in range(1, n + 1):
                        k += (t - 1) in positions
                        if rule(t, k) == "certified":
                            crossed += 1
                            break
                assert F(crossed, comb(n, m)) == exact
    # Same guarantee, more checks than the prior-posterior sequence when no defect is found.
    first = next(
        t for t in range(1, 1001) if spending_certifies(1000, 10, ALPHA, t, 0) == "certified"
    )
    assert first == 769 and checks_needed(1000, 10, ALPHA)[0] == 570


def test_closed_mode_matches_enumeration_including_two_modes():
    from backend.engines.audit import _argmax_f

    for n in range(1, 24):
        for t in range(n + 1):
            for k in range(t + 1):
                lo, hi = k, n - t + k
                chosen = _argmax_f(n, t, k, lo, hi)
                assert _f(n, t, k, chosen) == max(_f(n, t, k, m) for m in range(lo, hi + 1))
