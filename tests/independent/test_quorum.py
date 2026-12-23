from itertools import combinations
from random import Random

import pytest

from backend.engines.quorum import qualify


def test_random_bounds_against_set_oracle():
    rng = Random(2317)
    for _ in range(100):
        domains = list("abcdef")
        dependencies = {str(i): rng.sample(domains, rng.randint(1, 3)) for i in range(9)}
        t, b, q = rng.randrange(4), rng.randrange(3), rng.randint(1, 9)
        worst = min(
            9,
            b
            + max(
                sum(bool(set(deps) & set(failed)) for deps in dependencies.values())
                for failed in combinations(domains, t)
            ),
        )
        for limit in (1, 65536):
            r = qualify(
                dependencies, dict(zip(domains, domains)), list(dependencies), q, t, b, limit
            )
            assert r["affected_min"] <= worst <= r["affected_max"]
            if r["anti_capture"] is not None:
                assert r["anti_capture"] == (worst < q)
            if r["available"] is not None:
                assert r["available"] == (9 - worst >= q)
            if limit == 65536:
                assert r["status"] == "exact" and r["affected_min"] == worst


def test_redundancy_can_preserve_availability():
    graph = {str(i): [root] for i, root in enumerate("aabbc")}
    r = qualify(graph, {k: k for k in "abc"}, list(graph), 3, 1, 0)
    assert r["qualified"] is True and r["affected_max"] == 2
    r = qualify(graph | {"0": ["hidden"]}, {k: k for k in "abc"}, list(graph), 3, 1, 0)
    assert r["status"] == "incomplete_provenance" and r["qualified"] is None


def test_equivalent_domains_do_not_exhaust_search_budget():
    domains = {f"d{i:04}": f"d{i:04}" for i in range(3500)}
    report = qualify(
        {"vote": list(domains)},
        domains | {k: k for k in "wxyz"},
        ["vote", "w", "x", "y", "z"],
        3,
        1000,
        0,
        limit=1,
    )
    assert report["status"] == "exact" and report["affected_min"] == 5
    assert report["scenarios_examined"] == 1
    assert report["domain_failures"] == 1000 and report["individual_failures"] == 0
    assert "complete_declared_failure_domains" in report["assumptions"]


@pytest.mark.parametrize(
    "t,b,q,limit", [(True, 0, 1, 1), (0, -1, 1, 1), (0, 0, 2, 1), (0, 0, 1, 0)]
)
def test_invalid_limits(t, b, q, limit):
    with pytest.raises(ValueError):
        qualify({}, {"a": "A"}, ["a"], q, t, b, limit)
