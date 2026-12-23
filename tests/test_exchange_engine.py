"""Independent brute-force strong-core oracle on small strict housing markets."""

from itertools import permutations, product

from backend.engines.exchange import trading_cycles


def test_all_strict_three_agent_rankings():
    agents = "abc"
    for rankings in product(list(permutations(agents)), repeat=3):
        ranks = {a: rankings[i] for i, a in enumerate(agents)}
        offers = {a: {"resource": a, "wants": ranks[a][: ranks[a].index(a)]} for a in agents}
        cycles = trading_cycles(offers)
        assert cycles == trading_cycles(dict(reversed(offers.items())))
        assignment = {a: a for a in agents}
        for cycle in cycles:
            for i, a in enumerate(cycle):
                assignment[a] = cycle[(i + 1) % len(cycle)]
        assert sorted(assignment.values()) == list(agents)
        for size in range(1, 4):
            for ring in permutations(agents, size):
                gains = [
                    ranks[a].index(assignment[a]) - ranks[a].index(ring[(i + 1) % size])
                    for i, a in enumerate(ring)
                ]
                assert min(gains) < 0 or max(gains) == 0


def test_second_round_and_missing_preference():
    wants = {"a": "b", "b": "a", "c": "zbd", "d": "c", "e": "a"}
    assert trading_cycles({a: {"resource": a, "wants": list(w)} for a, w in wants.items()}) == [
        ["a", "b"],
        ["c", "d"],
    ]
