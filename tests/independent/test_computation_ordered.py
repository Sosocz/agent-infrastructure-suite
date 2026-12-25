"""Operations whose operand order matters: exact, replayable, and never merged with their mirror image."""

from random import Random

import pytest

from backend.engines.computation import Computation, evaluate


def one(operation, *operands, compact=False):
    values = {f"v{i}": v for i, v in enumerate(operands)}
    node = {"operation": operation, "parents": list(values)}
    spec = Computation(values=values, nodes={"x": node}, outputs=["x"])
    return int(evaluate(spec, compact=compact)["outputs"]["x"])


@pytest.mark.parametrize("compact", [False, True])
def test_each_operation_agrees_with_python(compact):
    random = Random(7)
    oracle = {
        "difference": lambda a, b: a - b,
        "quotient": lambda a, b: a // b,
        "remainder": lambda a, b: a % b,
        "equal": lambda a, b: int(a == b),
        "less": lambda a, b: int(a < b),
    }
    for _ in range(200):
        a, b, c = (random.randint(-20, 20) or 1 for _ in range(3))
        for operation, expected in oracle.items():
            assert one(operation, a, b, compact=compact) == expected(a, b), (operation, a, b)
        assert one("select", c - 1, a, b, compact=compact) == (a if c - 1 else b)


@pytest.mark.parametrize("compact", [False, True])
def test_mirror_images_are_two_expressions_and_the_packet_replays(compact):
    spec = Computation(
        values={"a": 7, "b": 3, "zero": 0},
        nodes={
            "ab": {"operation": "difference", "parents": ["a", "b"]},
            "ba": {"operation": "difference", "parents": ["b", "a"]},
            "again": {"operation": "difference", "parents": ["a", "b"]},
            "late": {"operation": "less", "parents": ["ab", "zero"]},
            "fee": {"operation": "select", "parents": ["late", "ba", "ab"]},
        },
        outputs=["ab", "ba", "again", "fee"],
    )
    result = evaluate(spec, compact=compact)
    assert result["outputs"] == {"ab": "4", "ba": "-4", "again": "4", "fee": "4"}
    digests = result["expression_sha256"]
    assert digests["ab"] == digests["again"] != digests["ba"] and result["operations_reused"] == 1
    replay = evaluate(Computation(**result["packet"]))
    for name in spec.outputs:
        alias = result.get("output_aliases", {}).get(name, name)
        assert replay["outputs"][alias] == result["outputs"][name]
        assert replay["expression_sha256"][alias] == digests[name]


@pytest.mark.parametrize("compact", [False, True])
def test_errors_are_refused_not_hidden(compact):
    with pytest.raises(ValueError, match="division_by_zero"):
        one("quotient", 1, 0, compact=compact)
    with pytest.raises(ValueError, match="division_by_zero"):
        one("remainder", 1, 0, compact=compact)
    for operation, count in (("difference", 3), ("less", 1), ("select", 2)):
        with pytest.raises(ValueError, match="wrong_number_of_parents"):
            one(operation, *range(1, count + 1))


def test_digests_of_the_first_operations_are_unchanged():
    """Certificates made before this version must still replay to the same digest."""
    spec = Computation(
        values={"a": 2, "b": 3},
        nodes={"s": {"operation": "sum", "parents": ["b", "a"]}},
        outputs=["s"],
    )
    for compact in (False, True):
        digest = evaluate(spec, compact=compact)["expression_sha256"]["s"]
        assert digest == "b0dc6b282011f4df996d88b27077e78d7a301f37479bbe708a8c090dae7b59a0"
