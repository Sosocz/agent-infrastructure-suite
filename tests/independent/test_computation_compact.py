from random import Random

from backend.engines import computation as c


def test_compact_packet_preserves_aliases_and_operand_multiplicity():
    raw = {
        "values": {"x": 3, "copy": 3, "y": 5, "unused": 9},
        "nodes": {
            "a": {"operation": "sum", "parents": ["x", "y"]},
            "b": {"operation": "sum", "parents": ["y", "copy"]},
            "res": {"operation": "product", "parents": ["a", "b"]},
        },
        "outputs": ["a", "b", "res", "x", "copy"],
    }
    spec = c.Computation.model_validate(raw)
    compact = c.evaluate(spec, compact=True)
    original = c.evaluate(spec)
    assert (
        compact["outputs"]
        == original["outputs"]
        == {"a": "8", "b": "8", "res": "64", "x": "3", "copy": "3"}
    )
    assert compact["unique_nodes"] == 4
    assert compact["output_aliases"]["a"] == compact["output_aliases"]["b"]
    assert compact["output_aliases"]["x"] == compact["output_aliases"]["copy"]
    replay = c.evaluate(c.Computation.model_validate(compact["packet"]))
    for original_name, compact_name in compact["output_aliases"].items():
        assert replay["outputs"][compact_name] == compact["outputs"][original_name]
        assert (
            replay["expression_sha256"][compact_name] == compact["expression_sha256"][original_name]
        )


def test_internal_value_reuse_does_not_depend_on_digest_collision(monkeypatch):
    monkeypatch.setattr(c, "fingerprint", lambda value: "same")
    spec = c.Computation(
        values={"x": 2, "y": 3},
        nodes={
            "sum": {"operation": "sum", "parents": ["x", "y"]},
            "product": {"operation": "product", "parents": ["x", "y"]},
        },
        outputs=["sum", "product"],
    )
    assert c.evaluate(spec, compact=True)["outputs"] == {"sum": "5", "product": "6"}


def test_compact_random_dags_round_trip():
    rng = Random(88)
    for _ in range(100):
        values = {f"v{i}": rng.randrange(-3, 4) for i in range(5)}
        nodes = {}
        for i in range(15):
            nodes[f"n{i}"] = {
                "operation": rng.choice(["sum", "min", "max", "product"]),
                "parents": rng.choices([*values, *nodes], k=3),
            }
        spec = c.Computation(values=values, nodes=nodes, outputs=["n13", "n14", "v1", "v2"])
        old = c.evaluate(spec)
        new = c.evaluate(spec, compact=True)
        assert (
            new["outputs"] == old["outputs"]
            and new["expression_sha256"] == old["expression_sha256"]
        )
        replay = c.evaluate(c.Computation.model_validate(new["packet"]))
        for source, target in new["output_aliases"].items():
            assert replay["outputs"][target] == new["outputs"][source]
            assert replay["expression_sha256"][target] == new["expression_sha256"][source]
