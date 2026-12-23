import pytest


def test_reproducible_workloads_and_independent_oracles():
    from research.datasets.workloads import suite

    first = suite(100)
    second = suite(100)
    assert (
        first.keys()
        == second.keys()
        == {
            "coverage",
            "contract",
            "economics",
            "failures",
            "datasets",
            "transfers",
            "experiments",
            "knowledge",
            "trust",
        }
    )
    for name, c in first.items():
        assert c.checksum == second[name].checksum
        assert c.run() == c.reference() == second[name].run(), name


def test_benchmark_gates_measurement_on_correctness():
    from research.benchmarks.run import measure
    from research.datasets.workloads import Case

    with pytest.raises(ValueError, match="divergent"):
        measure(Case("x", lambda: True, lambda: False), 3)
    result = measure(Case("y", lambda: 42, lambda: 42), 3)
    assert result["checksum"] == "y"
    for variant in ["engine", "reference"]:
        stats = result[variant]
        assert len(stats["samples_ns"]) == 3
        assert 0 < stats["p50_ns"] <= stats["p95_ns"] and stats["peak_bytes"] >= 0


def test_acyclic_prefix_required_even_if_no_work_remains():
    from backend.engines.transfers import plan

    with pytest.raises(ValueError, match="cycle"):
        plan({"a": ["b"], "b": ["a"]}, ["a", "b"])


def test_comparison_preserves_mixed_integer_exactness():
    from backend.engines.experiments import compare

    assert not compare([2**60 + 1], [float(2**60)])["within_tolerance"]
