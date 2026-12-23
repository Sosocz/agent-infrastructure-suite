from datetime import UTC, datetime, timedelta
from itertools import product

import pytest
from pydantic import ValidationError

from backend.engines.recheck import RecheckFact, RecheckInput, evaluate, replay

NOW = datetime(2026, 12, 19, 10, 1, tzinfo=UTC)
LIVE = {
    "version": "v1",
    "observed_at": "2026-12-19T11:00:00+01:00",
    "ttl_seconds": 61,
    "present": True,
}
ABSENT = LIVE | {"present": False, "coverage_complete": True}
RULES = {
    "buy": {"supports": [["ship", "stock"]]},
    "ship": {"supports": [["merchant"], ["carrier"]], "excludes": ["exception"]},
    "other": {"supports": [["stock"]]},
}


def report(**changes):
    facts = {"merchant": LIVE, "carrier": LIVE, "stock": LIVE, "exception": ABSENT}
    spec = RecheckInput(facts=facts | changes, claims=RULES)
    return evaluate(spec, NOW)


def test_selective_recheck_preserves_alternative_but_checks_new_exception():
    assert report()["affected"] == []
    lost = report(merchant=LIVE | {"invalidated": True})
    assert lost["affected"] == ["buy", "ship"]
    assert lost["claims"]["buy"] == "supported"
    assert lost["revalidate"] == ["merchant"]
    assert lost["can_execute"] is False
    exception = report(exception=LIVE)
    assert exception["claims"] == {
        "ship": "contradicted",
        "buy": "contradicted",
        "other": "supported",
    }
    assert exception["revalidate"] == []
    gap = report(exception=LIVE | {"present": False})
    assert gap["claims"]["buy"] == "recheck"
    assert gap["revalidate"] == ["exception"]


def test_clock_edges_version_change_and_withdrawal_are_not_negative_evidence():
    result = report(
        merchant=LIVE | {"ttl_seconds": 60},
        carrier=LIVE | {"current_version": "v2"},
        stock=LIVE | {"observed_at": NOW + timedelta(microseconds=1)},
        exception=ABSENT | {"invalidated": True},
    )
    assert result["facts"] == {
        "merchant": "expired",
        "carrier": "revalidate",
        "stock": "future",
        "exception": "invalidated",
    }
    assert set(result["claims"].values()) == {"recheck"}
    assert result["revalidate"] == sorted(result["facts"])


def test_all_81_assignments_against_full_three_valued_truth_table():
    # False < Unknown < True. A full, non-incremental oracle, without graph traversal.
    options = (ABSENT, LIVE | {"invalidated": True}, LIVE)
    states = ("contradicted", "recheck", "supported")
    for a, b, x, s in product(range(3), repeat=4):
        ship = min(max(a, b), 2 - x)
        expected = {"ship": states[ship], "buy": states[min(ship, s)], "other": states[s]}
        result = report(
            merchant=options[a], carrier=options[b], exception=options[x], stock=options[s]
        )
        assert result["claims"] == expected


@pytest.mark.parametrize(
    "claims",
    [
        {"a": {"supports": [["b"]]}, "b": {"supports": [["a"], ["x"]]}},
        {"a": {"supports": [["missing"]]}},
        {"x": {"supports": [["x"]]}},
        {"a": {"supports": [["x"]], "excludes": ["a"]}},
        {"a": {"supports": [["x"]], "excludes": ["x"]}},
        {"a": {"supports": [["x", "x"]]}},
        {"a": {"supports": [[]]}},
        {"a": {"supports": [["x"]] * 100}},
        {"a": {"supports": [["x"]], "execute": True}},
    ],
)
def test_malformed_rule_sets_rejected(claims):
    with pytest.raises(ValidationError):
        RecheckInput(facts={"x": LIVE}, claims=claims)


@pytest.mark.parametrize(
    "change",
    [
        {"present": "false"},
        {"ttl_seconds": True},
        {"coverage_complete": 1},
        {"observed_at": "2026-12-19T10:01:00"},
        {"observed_at": 123},
        {"observed_at": "0001-01-01T00:00:00+05:00"},
        {"ttl_seconds": 0},
        {"version": " v1"},
        {"invalidated": "true"},
    ],
)
def test_strict_data(change):
    with pytest.raises(ValidationError):
        report(stock=LIVE | change)


def test_deep_reverse_order_and_graph_budget():
    rules = {f"x{i}": {"supports": [[f"x{i - 1}"]]} for i in reversed(range(1, 1025))}
    graph = RecheckInput(facts={"x0": ABSENT}, claims=rules)
    assert evaluate(graph, NOW)["claims"]["x1024"] == "contradicted"
    facts = {str(i): LIVE for i in range(10)}
    with pytest.raises(ValidationError, match="too_many_references"):
        RecheckInput(facts=facts, claims={k: {"supports": [list(facts)]} for k in rules})


def test_replay_expiry_without_notification_and_no_history_rewrite():
    spec = RecheckInput(facts={"x": LIVE}, claims={"c": {"supports": [["x"]]}})
    at = NOW + timedelta(seconds=1)
    updates = [(at, {}), (at, {"x": RecheckFact(**(LIVE | {"observed_at": at}))})]
    expired, fresh = replay(spec, NOW, updates)
    assert expired["claims"] == {"c": "recheck"}
    assert fresh["claims"] == {"c": "supported"}
    assert evaluate(spec, at)["claims"] == expired["claims"]
    with pytest.raises(ValueError, match="unknown_source"):
        list(replay(spec, NOW, [(at, {"unknown": RecheckFact(**LIVE)})]))
    with pytest.raises(ValueError, match="invalid_replay_clock"):
        list(replay(spec, at, [(NOW, {})]))


def test_product_region_corrections_against_full_oracle():
    # Scenario from ais-rejeu-conclusions.py. A withdrawn document is not a refutation.
    missing = LIVE | {"invalidated": True}
    facts = {"cosmetic": LIVE}
    rules = {}
    for p, r in product(range(12), range(10)):
        key = f"{p}.{r}"
        facts[f"manual{p}"] = LIVE
        facts[f"matrix{p}"] = LIVE if p % 2 == 0 else missing
        facts[key] = ABSENT
        rules[f"claim{key}"] = {"supports": [[f"manual{p}"], [f"matrix{p}"]], "excludes": [key]}
    spec = RecheckInput(facts=facts, claims=rules)
    events = [
        ("0.3", LIVE),
        ("manual0", missing),
        ("1.2", ABSENT | {"coverage_complete": False}),
        ("0.3", ABSENT),
        ("matrix0", missing),
        ("cosmetic", missing),
        ("1.2", ABSENT),
        ("manual0", LIVE),
    ]
    changes = [(NOW, {key: RecheckFact(**value)}) for key, value in events]
    counts = []
    for i, result in enumerate(replay(spec, NOW, changes)):
        counts.append(len(result["affected"]))
        for p, r in product(range(12), range(10)):
            expected = "supported"
            if (p, r) == (0, 3) and i < 3:
                expected = "contradicted"
            elif (p == 0 and 4 <= i < 7) or ((p, r) == (1, 2) and 2 <= i < 6):
                expected = "recheck"
            assert result["claims"][f"claim{p}.{r}"] == expected
    assert counts == [1, 10, 1, 1, 10, 0, 1, 10]
