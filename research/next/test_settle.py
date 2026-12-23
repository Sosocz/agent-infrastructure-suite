"""Settle against exhaustive search: every affordable subset and every extreme answer."""

import random
from itertools import combinations, product

import pytest
from common import engine

e = engine("settle")


def reachable(items, goal, budget):
    seen = set()
    for n in range(len(items) + 1):
        for chosen in combinations(range(len(items)), n):
            if sum(items[i]["cost"] for i in chosen) > budget:
                continue
            for answer in product(*[(items[i]["low"], items[i]["high"]) for i in chosen]):
                known = dict(zip(chosen, answer))
                least = sum(known.get(i, x["low"]) for i, x in enumerate(items))
                most = sum(known.get(i, x["high"]) for i, x in enumerate(items))
                seen |= {"reached"} if least >= goal else {"not_reached"} if most < goal else set()
    return seen


def test_equals_exhaustive_search():
    rng = random.Random(5)
    kinds = set()
    for _ in range(400):
        items = []
        for _ in range(rng.randint(1, 5)):
            low = rng.randint(-3, 3)
            items.append({"low": low, "high": low + rng.randint(0, 4), "cost": rng.randint(1, 4)})
        goal = rng.randint(sum(i["low"] for i in items), sum(i["high"] for i in items) + 1)
        budget = rng.randint(0, 8)
        got, seen = e.settle(items, goal, budget), reachable(items, goal, budget)
        kinds.add(got["reason"])
        assert got["stop"] == (got["verdict"] != "open" or not seen)
        if got["verdict"] == "open":
            assert ("reached" in seen, "not_reached" in seen) == (
                got["can_still_reach"],
                got["can_still_fail"],
            )
            assert sum(items[i]["cost"] for i in got["most_useful"]) <= budget
        else:
            assert seen == {got["verdict"]}
    assert len(kinds) == 3


def test_decimals_are_exact():
    items = [{"low": 0.1, "high": 0.1}] * 3
    assert e.settle(items, 0.3, 0)["verdict"] == "reached"


@pytest.mark.parametrize(
    "bad",
    [{"low": 1, "high": 0}, {"low": 0, "high": 1, "cost": 0}, {"low": 0, "high": 1, "cost": 1.5}],
)
def test_bad_items(bad):
    with pytest.raises(ValueError):
        e.settle([bad], 1, 1)
