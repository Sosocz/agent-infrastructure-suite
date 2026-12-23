import pytest

from backend.engines import datasets, experiments, failures


def check_streams():
    assert datasets.fingerprint_stream([]) == datasets.fingerprint(b"")
    count = 0
    for k in range(1, 66):
        data = bytes(range(k * 3 - 1))
        expected = datasets.fingerprint(data, 3)
        for i in range(k):
            parts = (data[j : j + 5] for j in range(0, len(data), 5))
            proof = datasets.fingerprint_stream(parts, 3, index=i)
            assert all(proof[field] == value for field, value in expected.items())
            path = proof["path"]
            block = data[i * 3 : i * 3 + 3]
            assert datasets.verify_block(block, i, path, expected)
            assert not datasets.verify_block(bytes(len(block)), i, path, expected)
            assert not datasets.verify_block(block, i, [*path, "a" * 64], expected)
            if path:
                assert not datasets.verify_block(block, i, path[:-1], expected)
                assert not datasets.verify_block(block, i, ["0" * 64, *path[1:]], expected)
            count += 1
    return count


def test_streams():
    assert check_streams() == 2145
    with pytest.raises(ValueError):
        datasets.fingerprint_stream([b""], index=0)


def test_cohort_bound():
    assert failures.anytime_hoeffding(5, 100) == pytest.approx([0, 0.30881383], abs=1e-7)
    for k, n in [(0, 0), (-1, 4), (2, 1), (True, 1)]:
        with pytest.raises(ValueError):
            failures.anytime_hoeffding(k, n)


def test_decimal():
    assert experiments.compare(["0.1"], ["0.3"], abs_tol="0.2")["within_tolerance"]
    assert not experiments.compare(["0.1"], [0.1])["within_tolerance"]
    for bad in ["1e9999", " 1", "3/4", "NaN", "1" * 129]:
        with pytest.raises(ValueError):
            experiments.compare([1], [bad])


def check_updates():
    from random import Random

    from backend.engines.trust import CheckGraph

    rng = Random(5197)
    for _ in range(100):
        graph = {str(i): [str(j) for j in range(i) if rng.random() < 0.14] for i in range(40)}
        facts = dict.fromkeys(graph, True)
        view = CheckGraph(graph, facts)
        for _ in range(10):
            delta = {k: rng.choice([True, None, False]) for k in graph if rng.random() < 0.15}
            facts.update(delta)
            view.update(delta)
            expected = {}
            for task, parents in graph.items():
                states = [facts[task], *(expected[p] for p in parents)]
                expected[task] = False if False in states else None if None in states else True
            assert view.snapshot() == expected == view.full()
    return 1000


def test_retraction_and_cutoff():
    from backend.engines.trust import CheckGraph

    assert check_updates() == 1000
    graph = CheckGraph({"a": [], "b": ["a"], "c": ["b"]}, {"a": True, "b": False, "c": True})
    assert graph.update({"a": None}) == 2
    assert graph.snapshot()["c"] is False
    assert graph.update({"b": True}) == 2
    assert graph.snapshot()["c"] is None
    with pytest.raises(ValueError):
        graph.update({"b": False, "z": True})
    assert graph.snapshot() == graph.full()
    with pytest.raises(ValueError):
        CheckGraph({"a": ["a"]}, {})
