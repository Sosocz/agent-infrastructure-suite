from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
from itertools import permutations
from math import inf, nan
from statistics import mean

import pytest


def test_failure_bank_strict_compatibility_and_stable_ranking():
    from backend.engines.failures import search

    rows = [
        {"id": "z", "task": "PDF JSON structured", "environment": "py3.12"},
        {"id": "a", "task": "json pdf", "environment": "py3.12"},
        {"id": "b", "task": "json pdf", "environment": "py3.11"},
        {"id": "c", "task": "csv", "environment": "py3.12"},
    ]
    for order in permutations(rows):
        result = search(order, "PDF -> json", "py3.12")
        assert [x["id"] for x in result] == ["a", "z"]
        assert [x["score"] for x in result] == [1, 2 / 3]
    assert search(rows, "pdf", "py3.10") == []
    with pytest.raises(ValueError):
        search(rows, "?!", "py3.12")


def test_risk_requires_known_denominator():
    from backend.engines.failures import risk

    assert risk(4, None)["mean"] is None
    assert risk(0, 0)["mean"] is None
    data = risk(2, 8)
    assert data["mean"] == 0.25 and data["sample"] == 10
    assert data["variance"] == pytest.approx(27 / (144 * 13))
    assert risk(5, 0)["mean"] > risk(3, 0)["mean"]
    for args in [(-1, 3), (1, -1), (True, 1)]:
        with pytest.raises(ValueError):
            risk(*args)


def test_merkle_against_recursive_reference_odd_and_empty():
    from backend.engines.datasets import fingerprint

    def tree(parts):
        if not parts:
            return sha256(b"").digest()
        if len(parts) == 1:
            return sha256(b"\x00" + parts[0]).digest()
        k = 1 << ((len(parts) - 1).bit_length() - 1)
        return sha256(b"\x01" + tree(parts[:k]) + tree(parts[k:])).digest()

    for n in range(66):
        raw = bytes(range(n))
        info = fingerprint(raw, chunk_size=3)
        assert info["sha256"] == sha256(raw).hexdigest()
        assert info["merkle_root"] == tree([raw[i : i + 3] for i in range(0, n, 3)]).hex()
        assert info["bytes"] == n


def test_passport_all_single_bit_changes_detected():
    from backend.engines.datasets import fingerprint, verify

    raw = b"invoice\x00number"
    expected = fingerprint(raw, chunk_size=4)
    assert verify(raw, expected)
    for i in range(len(raw) * 8):
        changed = bytearray(raw)
        changed[i // 8] ^= 1 << (i % 8)
        assert not verify(bytes(changed), expected)
    assert not verify(raw, expected | {"merkle_root": "0" * 64})
    with pytest.raises(ValueError):
        fingerprint(raw, 0)


def test_transfer_partial_mission_and_graph_failures():
    from backend.engines.transfers import plan

    deps = {
        "publish": ["audit", "review"],
        "audit": ["extract"],
        "review": ["extract"],
        "extract": [],
    }
    p = plan(deps, ["extract"])
    assert p["remaining"] == ["audit", "review", "publish"]
    assert p["ready"] == ["audit", "review"]
    assert p["required_results"] == ["extract"]
    assert plan(deps, list(deps))["remaining"] == []
    for graph, done in [
        ({"a": ["b"]}, []),
        ({"a": ["a"]}, []),
        ({"a": ["b"], "b": ["a"]}, []),
        (deps, ["x"]),
        (deps, ["review"]),
        (deps, ["extract", "extract"]),
    ]:
        with pytest.raises(ValueError):
            plan(graph, done)


def test_transfer_deep_chain_avoids_recursive_limit():
    from backend.engines.transfers import plan

    graph = {str(i): [str(i - 1)] if i else [] for i in range(5000)}
    assert plan(graph, [])["remaining"] == list(graph)


def test_knowledge_clock_and_revalidation():
    from backend.engines.knowledge import status

    t = datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=2)))
    now = t.astimezone(UTC)
    for seconds, state in [(0, "valid"), (59.999999, "valid"), (60, "expired"), (61, "expired")]:
        result = status(t, now + timedelta(seconds=seconds), 60, half_life_seconds=60)
        assert result["status"] == state
        assert result["usable"] == (state == "valid")
    assert status(t, now + timedelta(seconds=60), 60, half_life_seconds=60)["freshness"] == 0.5
    assert status(t, now, 60, source_changed=True)["status"] == "revalidate"
    assert status(t, now, 60, invalidated=True, source_changed=True)["status"] == "invalidated"
    assert status(t, now - timedelta(seconds=1), 60)["status"] == "future"
    for other, ttl in [(now.replace(tzinfo=None), 60), (now, 0), (now, -1)]:
        with pytest.raises(ValueError):
            status(t, other, ttl)


def test_experiment_rebuilt_from_data_only_manifest():
    import json
    from random import Random

    from backend.engines.experiments import compare

    manifest = {"algorithm": "uniform-mean", "seed": 123, "size": 20}

    def run(config):
        rng = Random(config["seed"])
        return [mean(rng.random() for _ in range(config["size"])) for _ in range(5)]

    reference = run(manifest)
    replay = run(json.loads(json.dumps(manifest)))
    assert compare(reference, replay)["within_tolerance"]
    assert not compare(reference, run(manifest | {"seed": 124}))["within_tolerance"]
    x = compare([0, 2, 4], [0.125, 2.25, 4], abs_tol=0.125, rel_tol=0.1)
    assert x["mismatches"] == [1]
    assert x["mean_delta"] == 0.125 and x["sample_sd"] == 0.125
    assert compare([0], [0])["sample_sd"] is None


def test_experiment_extremes_cannot_claim_equality():
    from backend.engines.experiments import compare

    for a, b in [
        ([], []),
        ([1], []),
        ([nan], [nan]),
        ([inf], [inf]),
        ([-1e308], [1e308]),
        ([True], [1]),
    ]:
        with pytest.raises(ValueError):
            compare(a, b)
    for tol in (nan, inf, -1):
        with pytest.raises(ValueError):
            compare([1], [1], abs_tol=tol)
    assert not compare([2**60], [2**60 + 1])["within_tolerance"]
