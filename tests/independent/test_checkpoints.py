from itertools import combinations

from research.collective.checkpoints import choose, fixture, line


def test_budget_frontier(tmp_path):
    cards, reusable = fixture(tmp_path, ["a", "e"])
    assert reusable == {"d", "f", "g", "h"}
    required = {"c": {"a", "b", "c"}, **{k: {k} for k in "def"}}
    for budget in (0, 40, 80, 125, 240):
        selected = choose(cards, list(required), list(cards), budget, "budget")
        assert sum(len(line(cards[k]).encode()) for k in selected) <= budget
        value = sum(group <= set(selected) for group in required.values())
        for size in range(len(cards) + 1):
            for subset in combinations(cards, size):
                if sum(len(line(cards[k]).encode()) for k in subset) <= budget:
                    assert sum(group <= set(subset) for group in required.values()) <= value
