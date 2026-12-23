from datetime import timedelta

from backend.math_engine import costs, coverage, verdict


def test_only_independent_success_with_artifact_counts_once():
    rows = [
        {"item": "a", "status": "success", "sha256": "a" * 64},
        {"item": "b", "status": "failed"},
        {"item": "c", "status": "success"},
    ]
    result = coverage(
        {"a": 3, "b": 1, "c": 1},
        [
            ("observer", rows),
            ("observer", rows[:1]),
            ("agent", [{"item": "b", "status": "success", "sha256": "c" * 64}]),
        ],
    )
    assert result["missing"] == ["b", "c"]
    assert result["validated"] == 1
    assert result["claimed"] == 1
    assert result["duplicates"] == 1
    assert result["errors"] == 1
    assert result["weighted_ratio"] == 0.6
    assert result["ratio"] == 1 / 3


def test_contract_does_not_round_to_pass_or_accept_unsettled_budget():
    facts = {
        "done": 999999999,
        "total": 1000000000,
        "elapsed": timedelta(seconds=5, microseconds=1),
        "bill": 10,
        "settled": False,
        "reviewed": False,
        "formats": {"csv"},
    }
    rules = {
        "minimum_coverage": "1",
        "maximum_cost_micros": 10,
        "deadline_seconds": 5,
        "human_review": True,
        "output_format": "json",
    }
    assert set(verdict(rules, **facts)) == {
        "coverage",
        "deadline",
        "cost_unconfirmed",
        "review",
        "format",
    }
    assert (
        verdict(
            rules,
            **(
                facts
                | {
                    "done": 1000000000,
                    "elapsed": timedelta(seconds=5),
                    "reviewed": True,
                    "settled": True,
                    "formats": {"json"},
                }
            ),
        )
        == []
    )


def test_billed_supersedes_estimate_in_either_order():
    row = {
        "charge_id": "c",
        "category": "model",
        "attempt": "first",
        "model": "ai1",
        "amount_micros": 99,
        "basis": "estimated",
        "outcome": "failed",
    }
    final = row | {"amount_micros": 102, "basis": "billed"}
    for rows in ([row, final, final], [final, row]):
        total = costs(rows)
        assert total["billed_micros"] == total["failed_micros"] == 102
        assert total["estimated_micros"] == 0
        assert total["by_category"] == {"model": 102}


def test_ten_thousand_obligations():
    expected = {f"d{i}": 1 for i in range(10000)}
    items = [{"item": k, "status": "success", "sha256": "b" * 64} for k in list(expected)[:9480]]
    r = coverage(expected, [("observer", items)])
    assert r["ratio"] == 0.948
    assert len(r["missing"]) == 520
