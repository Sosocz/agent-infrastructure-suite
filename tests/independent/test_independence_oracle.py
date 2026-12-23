"""Independent integer-programming oracle for budgeted evidence packing."""

from random import Random

import pytest

from backend.engines.independence import disjoint


@pytest.mark.parametrize("seed", range(8))
def test_certified_interval_contains_integer_optimum(seed):
    cp_model = pytest.importorskip("ortools.sat.python.cp_model")
    rng = Random(seed)
    evidence = {}
    for component in range(1 + seed % 3):
        roots = [f"{component}:{i}" for i in range(10)]
        for i in range(22):
            evidence[f"{component}/{i}"] = set(rng.sample(roots, rng.randint(2, 4)))

    model = cp_model.CpModel()
    chosen = {item: model.new_bool_var(item) for item in evidence}
    for root in set.union(*evidence.values()):
        model.add_at_most_one(chosen[k] for k, origins in evidence.items() if root in origins)
    model.maximize(sum(chosen.values()))
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    assert solver.solve(model) == cp_model.OPTIMAL
    optimum = sum(solver.value(var) for var in chosen.values())

    for limit in (1, 16, 512, 65536):
        report = disjoint(evidence, limit=limit)
        witness = [evidence[k] for k in report["selected"]]
        assert len(witness) == report["lower"]
        assert sum(map(len, witness)) == len(set().union(*witness))
        assert report["lower"] <= optimum <= report["upper"]
        if report["optimal"]:
            assert report["lower"] == optimum
