from random import Random

import pytest

from backend.engines.topology import analytical_bounds
from research.validation.engines_counter import random_shop, reference

pytest.importorskip("ortools")
from research.v2.agent_prices import certify, priced


def test_single_bottleneck():
    tasks = {
        str(i): {
            "parents": [],
            "options": {"fast": {"duration": 1, "cost": 0}, "other": {"duration": 1, "cost": 10}},
        }
        for i in range(4)
    }
    assert analytical_bounds(tasks, 2)["cost"] == 0
    assert priced(tasks, 2)["lower"] == 20
    with pytest.raises(ValueError):
        certify(tasks, 2, {"fast": -1, "other": 0})


def test_per_agent_lower_bounds():
    rng = Random(571)
    feasible = 0
    for _ in range(150):
        tasks, d, _ = random_shop(rng)
        opt = reference(tasks, d, 1000)
        if opt is None:
            continue
        feasible += 1
        report = priced(tasks, d)
        assert analytical_bounds(tasks, d)["cost"] <= report["lower"] <= opt[0]
        assert report["lower"] == certify(tasks, d, report["prices"])
    assert feasible > 80
