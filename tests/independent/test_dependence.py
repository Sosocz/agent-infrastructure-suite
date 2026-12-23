from fractions import Fraction as F
from itertools import combinations, product

import pytest

from research.collective.dependence import extrema


def test_three_errors_and_infeasible_dependence():
    assert [row[0] for row in extrema(3, 2, F(1, 10), F(1, 100))] == [F(1, 100), F(3, 100)]
    with pytest.raises(ValueError):
        extrema(5, 3, F(1, 2), F(0))
    with pytest.raises(ValueError):
        extrema(3, 1, 0.1, 0.01)
    assert [row[0] for row in extrema(7, 4, F(1, 5), F(1, 5))] == [F(1, 5)] * 2


def test_full_joint_law_against_moment_lp():
    lp = pytest.importorskip("ortools.linear_solver.pywraplp")
    for n in range(3, 8):
        for p in (F(1, 10), F(1, 2)):
            for pair in (p * p, (p * p + p) / 2):
                k = n // 2 + 1
                solver = lp.Solver.CreateSolver("GLOP")
                law = {x: solver.NumVar(0, 1, "") for x in product((0, 1), repeat=n)}
                solver.Add(sum(law.values()) == 1)
                for i in range(n):
                    solver.Add(sum(v for x, v in law.items() if x[i]) == float(p))
                for i, j in combinations(range(n), 2):
                    solver.Add(sum(v for x, v in law.items() if x[i] and x[j]) == float(pair))
                target = sum(v for x, v in law.items() if sum(x) >= k)
                for direction, (value, witness) in zip(
                    (solver.Minimize, solver.Maximize), extrema(n, k, p, pair), strict=True
                ):
                    direction(target)
                    assert solver.Solve() == lp.Solver.OPTIMAL
                    assert solver.Objective().Value() == pytest.approx(float(value), abs=1e-8)
                    assert sum(witness.values()) == 1 and min(witness.values()) >= 0
                    assert sum(i * v for i, v in witness.items()) == n * p
                    assert sum(i * (i - 1) * v for i, v in witness.items()) == n * (n - 1) * pair
