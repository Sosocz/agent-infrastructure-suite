import pytest

from backend.engines.topology import fixed_risk


@pytest.mark.parametrize(
    ("graph", "risks", "expected", "witness"),
    [
        ({"s": [], "a": ["s"], "b": ["a"], "t": ["b"]}, {"a": 20000, "b": 10000}, 10000, ["b"]),
        (
            {"s": [], "a": ["s"], "b": ["s"], "t": ["a", "b"]},
            {"a": 20000, "b": 10000},
            30000,
            ["a", "b"],
        ),
        ({"s": [], "t": []}, {}, 0, []),
        ({"s": [], "t": ["s"]}, {}, 1000000, None),
        (
            {"s": [], "a": ["s"], "b": ["s"], "t": ["a", "b"]},
            {"a": 800000, "b": 800000},
            1000000,
            ["a", "b"],
        ),
    ],
)
def test_architecture_witness(graph, risks, expected, witness):
    pytest.importorskip("ortools")
    r = fixed_risk(graph, ["s"], ["t"], risks)
    assert (r["worst_open_path_ppm"], r["cut"]) == (expected, witness)
    assert (
        r["revision"]
        == fixed_risk(dict(reversed(list(graph.items()))), ["s"], ["t"], risks)["revision"]
    )


def test_multiple_sources_and_effects():
    pytest.importorskip("ortools")
    g = {"a": [], "b": [], "x": ["a", "b"], "y": ["a", "b"], "p": ["x"], "q": ["y"]}
    r = fixed_risk(g, ["a", "b"], ["p", "q"], {"x": 0, "y": 1})
    assert r["worst_open_path_ppm"] == 1
    assert fixed_risk(g, ["a", "b"], ["p", "q"], {"x": 1, "y": 1})["revision"] != r["revision"]
    with pytest.raises(ValueError):
        fixed_risk(g, ["a"], ["p"], {"x": True})
