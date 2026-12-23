"""R11 / R12 experimental engines against oracles that do not share their code.

R11 oracle: exhaustive enumeration of possible worlds and of their posterior partitions (the
reference program of research/r2/reference uses the same formulation, extended here to critical
obligations). R12 oracle: full recomputation of the DAG.
"""

import random
import time
from fractions import Fraction as F
from functools import lru_cache
from itertools import product
from pathlib import Path

from backend.engines.adaptive import (
    adaptive_policy,
    next_inspection,
    policy_cost,
    required_weight,
    verdict,
)
from backend.engines.trust import CheckGraph, hybrid_budget

ROOT = Path(__file__).resolve().parents[1]


def world_oracle(weights, costs, probs, required, critical=()):
    items = list(weights)
    worlds = list(product((0, 1), repeat=len(items)))
    mass = []
    for world in worlds:
        m = F(1)
        for i, x in zip(items, world, strict=True):
            m *= probs[i] if x else 1 - probs[i]
        mass.append(m)
    truth = [
        sum(weights[i] * x for i, x in zip(items, w, strict=True)) >= required
        and all(w[items.index(c)] for c in critical)
        for w in worlds
    ]

    @lru_cache(None)
    def search(ids):
        if len({truth[j] for j in ids}) == 1:
            return F(0)
        total = sum(mass[j] for j in ids)
        best = None
        for k, i in enumerate(items):
            yes = tuple(j for j in ids if worlds[j][k])
            no = tuple(j for j in ids if not worlds[j][k])
            if not yes or not no:
                continue
            v = (
                costs[i]
                + (sum(mass[j] for j in yes) * search(yes) + sum(mass[j] for j in no) * search(no))
                / total
            )
            best = v if best is None or v < best else best
        return best

    return search(tuple(range(len(worlds))))


def instance(rng, n, unit):
    items = [f"i{k}" for k in range(n)]
    w = {i: 1 if unit else rng.choice([1, 1, 2, 3, 7]) for i in items}
    c = {i: rng.choice([1, 2, 3, 5, 13]) for i in items}
    p = {i: F(rng.randrange(1, 20), 20) for i in items}
    return w, c, p, rng.randrange(1, sum(w.values()) + 1)


def test_reference_example():
    w = dict.fromkeys("ABC", 1)
    c = dict.fromkeys("ABC", 1)
    p = {"A": F(1, 2), "B": F(9, 10), "C": F(1, 10)}
    assert next_inspection(w, c, p, 2)["next"] == "A"
    assert policy_cost(w, c, p, 2, adaptive_policy(w, c, p, 2)) == F(21, 10)
    assert next_inspection(w, c, p, 2, state={"A": True})["next"] == "B"
    assert next_inspection(w, c, p, 2, state={"A": False})["next"] == "C"


def test_k_of_n_rule_is_optimal_for_unit_weights():
    rng = random.Random(1501)
    for _ in range(150):
        w, c, p, t = instance(rng, rng.randrange(1, 7), unit=True)
        assert next_inspection(w, c, p, t)["method"] == "k_of_n"
        assert policy_cost(w, c, p, t, adaptive_policy(w, c, p, t)) == world_oracle(w, c, p, t)


def test_dp_is_optimal_for_weights_and_critical_obligations():
    rng = random.Random(1502)
    for _ in range(150):
        w, c, p, t = instance(rng, rng.randrange(1, 6), unit=False)
        critical = rng.sample(list(w), rng.randrange(0, min(3, len(w) + 1)))
        step = next_inspection(w, c, p, t, critical=critical)
        oracle = world_oracle(w, c, p, t, critical)
        if step["verdict"] is not None:
            assert oracle == 0
            continue
        if step["method"] == "dp":  # all-unit draws without critical items go to the k-of-n rule
            value = F(int(step["expected_cost"]["num"]), int(step["expected_cost"]["den"]))
            assert value == oracle
        assert (
            policy_cost(
                w, c, p, t, adaptive_policy(w, c, p, t, critical=critical), critical=critical
            )
            == oracle
        )


def test_verdict_never_depends_on_probabilities():
    rng = random.Random(1503)
    for _ in range(400):
        w, c, p, t = instance(rng, rng.randrange(1, 7), unit=rng.random() < 0.5)
        critical = rng.sample(list(w), min(len(w), rng.randrange(0, 2)))
        world = {i: rng.random() < 0.5 for i in w}
        state = {}
        while (step := next_inspection(w, c, p, t, state=state, critical=critical))[
            "verdict"
        ] is None:
            state[step["next"]] = world[step["next"]]
        truth = sum(w[i] for i in w if world[i]) >= t and all(world[i] for i in critical)
        assert step["verdict"] == ("pass" if truth else "fail")
        assert verdict(w, t, world, critical) == step["verdict"]


def test_limits_and_scale():
    rng = random.Random(1504)
    big = {f"i{k}": rng.choice([2, 3, 5]) for k in range(40)}
    probs = dict.fromkeys(big, F(1, 2))
    step = next_inspection(big, big, probs, 30, max_states=5_000)
    assert step["method"] == "limit" and step["next"] is None
    unit = dict.fromkeys((f"u{k}" for k in range(20_000)), 1)
    started = time.perf_counter()
    assert next_inspection(unit, unit, dict.fromkeys(unit, F(9, 10)), 19_000)["method"] == "k_of_n"
    assert time.perf_counter() - started < 5
    assert required_weight({"a": 3, "b": 4}, "0.5") == 4


def random_dag(rng, n):
    graph = {}
    for k in range(n):
        parents = rng.sample(range(k), min(k, rng.randrange(0, 3)))
        graph[f"t{k}"] = [f"t{j}" for j in parents]
    return graph


def test_hybrid_update_equals_full_recomputation():
    rng = random.Random(1505)
    fallbacks = 0
    for _ in range(120):
        n = rng.randrange(2, 60)
        graph = random_dag(rng, n)
        facts = {t: rng.choice([True, True, None, False]) for t in graph}
        view = CheckGraph(graph, facts)
        for _ in range(8):
            picked = rng.sample(list(graph), min(n, rng.randrange(1, 4)))
            changes = {t: rng.choice([True, None, False]) for t in picked}
            budget = rng.choice([0, 1, 3, hybrid_budget(n, 0.6), n])
            result = view.update_hybrid(changes, budget)
            assert view.snapshot() == view.full()
            assert result["evaluations"] <= budget + n
            fallbacks += result["mode"] == "full"
    assert fallbacks > 0


def test_critical_iterator_survives_validation_and_policy_reuse():
    args = ({"a": 1}, {"a": 3}, {"a": F(1, 2)}, 0)
    assert verdict(args[0], 0, {}, iter(["a"])) is None
    step = next_inspection(*args, critical=iter(["a"]))
    assert step["verdict"] is None and step["next"] == "a"
    policy = adaptive_policy(*args, critical=iter(["a"]))
    assert policy({}) == policy({}) == "a"
    assert policy_cost(*args, policy, critical=iter(["a"])) == 3
