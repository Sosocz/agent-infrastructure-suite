from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
from itertools import product

import pytest

from backend.engines import datasets, experiments, failures, knowledge, transfers, trust
from research.datasets.workloads import recursive_tree


def test_p20_to_p22_wilson_contraction():
    assert failures.risk(4, None)["wilson_95"] is None
    for fraction in range(11):
        previous = 2
        for scale in range(1, 151):
            result = failures.risk(fraction * scale, (10 - fraction) * scale)
            low, high = result["wilson_95"]
            assert 0 < result["mean"] < 1 and 0 <= low <= fraction / 10 <= high <= 1
            assert high - low < previous
            previous = high - low


def test_p26_to_p30_merkle_boundaries():
    for n in range(66):
        raw = bytes(range(n))
        out = datasets.fingerprint(raw, 1)
        if n:
            assert recursive_tree(raw, 1) == (out["sha256"], out["merkle_root"])
            changed = datasets.fingerprint(bytes([255]) + raw[1:], 1)
            assert all(changed[k] != out[k] for k in ("sha256", "merkle_root"))
        else:
            assert out["merkle_root"] == sha256(b"").hexdigest()
        assert datasets.verify(raw, out)
    assert (
        datasets.fingerprint(b"ab", 1)["merkle_root"]
        != datasets.fingerprint(b"ab", 2)["merkle_root"]
    )


def test_p32_to_p35_all_forward_edge_graphs():
    edges = [(i, j) for i in range(4) for j in range(i)]
    for mask in range(1 << len(edges)):
        graph = {str(i): [] for i in range(4)}
        for bit, (i, j) in enumerate(edges):
            if mask & (1 << bit):
                graph[str(i)].append(str(j))
        for prefix in range(5):
            done = list(graph)[:prefix]
            plan = transfers.plan(graph, done)
            order = done + plan["remaining"]
            assert set(order) == set(graph) and len(order) == len(graph)
            for task, parents in graph.items():
                assert all(order.index(p) < order.index(task) for p in parents)
            assert set(plan["required_results"]) == {
                p for t in plan["remaining"] for p in graph[t] if p in done
            }


def test_p38_to_p40_symmetry():
    for a, b in product([0, 1.0, 2**53, 2**53 + 1, 1e-20, -4.5], repeat=2):

        def match(x, y):
            return experiments.compare([x], [y], rel_tol=0.01)["within_tolerance"]

        assert match(a, a)
        assert match(a, b) == match(b, a)


def test_p43_to_p47_timezones_and_decay():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    zone = timezone(timedelta(hours=5, minutes=30))
    for offset in (-1, 0, 1, 59999999, 60000000, 60000001):
        now = start + timedelta(microseconds=offset)
        base = knowledge.status(start, now, 60)
        assert base["usable"] == (0 <= offset < 60000000)
        for half in (0.01, 1, 60, 1e6):
            assert (
                knowledge.status(start, now.astimezone(zone), 60, half_life_seconds=half)["status"]
                == base["status"]
            )


def test_p48_to_p50_severity_and_grouping():
    levels = {"a": "critical", "b": "major", "c": "info"}
    for x, y, z in product((False, None, True), repeat=3):
        data = {"a": x, "b": y, "c": z}
        assert trust.assess_profile(levels, data) == trust.assess({"b": y, "a": x})
        mapping = {"accept": True, "unknown": None, "reject": False}
        group = mapping[trust.assess({"b": y, "c": z})["decision"]]
        assert trust.assess(data)["decision"] == trust.assess({"a": x, "group": group})["decision"]
    assert trust.assess_profile(levels, {"b": True})["decision"] == "unknown"
    with pytest.raises(ValueError):
        trust.assess_profile({"note": "info"}, {"note": True})
