"""Independent generated and SMT checks; these have no runtime dependencies."""

from fractions import Fraction
from math import comb

from hypothesis import given, settings
from hypothesis import strategies as st
from z3 import And, If, Ints, Not, Solver, unsat

from backend.engines.audit import hypergeom_cdf, ppr_certifies


@st.composite
def population_cases(draw):
    n = draw(st.integers(1, 500))
    bad = draw(st.integers(0, n))
    draws = draw(st.integers(0, n))
    k = draw(st.integers(0, draws))
    return n, bad, draws, k


@given(population_cases())
@settings(max_examples=150, deadline=None, derandomize=True, database=None)
def test_generated_exact_hypergeom(case):
    n, bad, draws, k = case
    expected = Fraction(
        sum(comb(bad, j) * comb(n - bad, draws - j) for j in range(k + 1)), comb(n, draws)
    )
    assert hypergeom_cdf(n, bad, draws, k) == expected


@given(population_cases())
@settings(max_examples=100, deadline=None, derandomize=True, database=None)
def test_generated_uniform_ppr(case):
    n, tolerance, t, k = case
    tolerance = min(tolerance, n - 1)
    if k > tolerance:
        expected = "refuted"
    elif t - k > n - tolerance - 1:
        expected = "proved"
    else:
        worst = max(comb(m, k) * comb(n - m, t - k) for m in range(tolerance + 1, n + 1))
        expected = "certified" if worst * (t + 1) * 20 <= comb(n, t) else "continue"
    assert ppr_certifies(n, tolerance, Fraction(1, 20), t, k) == expected


def test_economic_settlement_conservation_unbounded():
    """Prove the arithmetic layer of settlement, conditional on a held bound."""
    free, held, spent, cap, uncovered, bound, amount = Ints(
        "free held spent cap uncovered bound amount"
    )
    initial = And(
        free >= 0,
        held >= 0,
        spent >= 0,
        cap >= 0,
        uncovered >= 0,
        free + held + spent == cap + uncovered,
        bound >= 0,
        bound <= held,
        amount >= 0,
    )
    free_after = free + If(bound >= amount, bound - amount, 0)
    held_after = held - bound
    spent_after = spent + amount
    uncovered_after = uncovered + If(amount > bound, amount - bound, 0)
    solver = Solver()
    solver.add(
        initial,
        Not(
            And(
                free_after >= 0,
                held_after >= 0,
                spent_after >= 0,
                uncovered_after >= 0,
                free_after + held_after + spent_after == cap + uncovered_after,
            )
        ),
    )
    assert solver.check() == unsat
