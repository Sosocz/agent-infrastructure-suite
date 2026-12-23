import pytest

from backend.engines.computation import Computation, evaluate


@pytest.mark.parametrize("compact", [False, True])
def test_bitset_packet_replays(compact):
    spec = Computation(
        values={"a": 5, "b": 6},
        nodes={
            "common": {"operation": "bit_and", "parents": ["a", "b"]},
            "either": {"operation": "bit_or", "parents": ["a", "b"]},
            "difference": {"operation": "bit_xor", "parents": ["either", "common"]},
            "alias": {"operation": "bit_xor", "parents": ["common", "either"]},
        },
        outputs=["difference", "alias"],
    )
    result = evaluate(spec, compact=compact)
    assert result["outputs"] == {"difference": "3", "alias": "3"}
    assert result["operations_reused"] == 1
    replay = evaluate(Computation(**result["packet"]))
    for name in spec.outputs:
        alias = result.get("output_aliases", {}).get(name, name)
        assert replay["outputs"][alias] == result["outputs"][name]
        assert replay["expression_sha256"][alias] == result["expression_sha256"][name]


@pytest.mark.parametrize("compact", [False, True])
def test_negative_bitset_rejected(compact):
    spec = Computation(
        values={"a": -1},
        nodes={
            "x": {"operation": "bit_and", "parents": ["a"]},
        },
        outputs=["x"],
    )
    with pytest.raises(ValueError, match="negative_bitset"):
        evaluate(spec, compact=compact)
