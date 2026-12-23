"""Independent coalition oracle for strict one-endowment TTC markets."""

from itertools import combinations, permutations
from random import Random

from backend.engines.exchange import trading_cycles


def allocation(offers):
    result = {a: a for a in offers}
    for cycle in trading_cycles(offers):
        for i, actor in enumerate(cycle):
            result[actor] = cycle[(i + 1) % len(cycle)]
    return result


def test_ttc_core_against_all_coalition_permutations():
    rng = Random(7839)
    for size in (4, 5, 6):
        agents = tuple(range(size))
        for _ in range(50):
            ranks = {a: rng.sample(agents, size) for a in agents}
            offers = {a: {"resource": a, "wants": r[: r.index(a)]} for a, r in ranks.items()}
            got = allocation(offers)
            assert sorted(got.values()) == list(agents)
            for n in range(1, size + 1):
                for coalition in combinations(agents, n):
                    for alternative in permutations(coalition):
                        improvements = [
                            ranks[a].index(got[a]) - ranks[a].index(b)
                            for a, b in zip(coalition, alternative, strict=True)
                        ]
                        assert not (min(improvements) >= 0 and max(improvements) > 0)
