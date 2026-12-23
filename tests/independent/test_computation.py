from math import prod
from random import Random

import pytest
from pydantic import ValidationError

from backend.engines.computation import Computation, evaluate


def example():
    return {
        "values": {"x": 3, "y": 5, "unused": 100},
        "nodes": {
            "one": {"operation": "sum", "parents": ["x", "y"]},
            "two": {"operation": "sum", "parents": ["y", "x"]},
            "answer": {"operation": "product", "parents": ["one", "two"]},
            "irrelevant": {"operation": "sum", "parents": ["unused"]},
        },
        "outputs": ["answer"],
    }


def test_common_terms_and_output_packet_are_exact():
    spec = Computation.model_validate(example())
    result = evaluate(spec)
    assert result["outputs"] == {"answer": "64"}
    assert result["operations_reused"] == 1 and result["operations_evaluated"] == 2
    assert result["retained_nodes"] == 5 and result["provided_nodes"] == 7
    replay = evaluate(Computation.model_validate(result["packet"]))
    assert replay["outputs"] == result["outputs"]
    assert replay["expression_sha256"] == result["expression_sha256"]
    assert result["packet_bytes"] < result["input_bytes"]


def test_random_graphs_against_recursive_arithmetic():
    rng = Random(2320)
    operators = {"sum": sum, "product": prod, "min": min, "max": max}
    for _ in range(100):
        values = {str(i): rng.randint(-3, 3) for i in range(4)}
        nodes = {}
        for i in range(4, 14):
            nodes[str(i)] = {
                "operation": rng.choice(list(operators)),
                "parents": rng.choices(list(values) + list(nodes), k=2),
            }

        def oracle(key, values=values, nodes=nodes):
            if key in values:
                return values[key]
            node = nodes[key]
            return operators[node["operation"]]([oracle(p) for p in node["parents"]])

        result = evaluate(
            Computation.model_validate(
                {
                    "values": values,
                    "nodes": nodes,
                    "outputs": ["12", "13"],
                }
            )
        )
        assert result["outputs"] == {key: str(oracle(key)) for key in ("12", "13")}
        replay = evaluate(Computation.model_validate(result["packet"]))
        assert result["outputs"] == replay["outputs"]
        assert result["expression_sha256"] == replay["expression_sha256"]


def test_repeated_operands_are_preserved_and_zero_product_is_bounded():
    result = evaluate(
        Computation.model_validate(
            {
                "values": {"x": 3},
                "nodes": {"double": {"operation": "sum", "parents": ["x", "x"]}},
                "outputs": ["double"],
            }
        )
    )
    assert result["outputs"]["double"] == "6"
    raw = {
        "values": {"x": 7, "zero": 0},
        "nodes": {"p": {"operation": "product", "parents": ["x", "x", "zero"]}},
        "outputs": ["p"],
        "max_result_bits": 3,
    }
    assert evaluate(Computation.model_validate(raw))["outputs"]["p"] == "0"
    raw["nodes"]["p"]["parents"].pop()
    with pytest.raises(ValueError, match="result_bit_limit"):
        evaluate(Computation.model_validate(raw))


def test_cycles_and_unknown_references_rejected():
    raw = example()
    raw["nodes"]["answer"]["parents"] = ["answer"]
    with pytest.raises(ValidationError):
        Computation.model_validate(raw)
    raw["nodes"]["answer"]["parents"] = ["missing"]
    with pytest.raises(ValidationError):
        Computation.model_validate(raw)
