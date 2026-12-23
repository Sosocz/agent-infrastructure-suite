"""Independent checks of the S2 bricks: brute force, enumeration, simulation. Development seed only.

python -m pytest research/next/test_s2.py -q
"""

import random
from itertools import combinations, product
from math import comb

import host
import pytest
from common import engine


def test_semantic_contract_is_the_cheapest_sufficient_projection():
    e, rng = engine("semantic_contract"), random.Random(41001)
    for _ in range(60):
        n = rng.randint(2, 6)
        rows = [[rng.randint(0, 2) for _ in range(n)] for _ in range(rng.randint(2, 25))]
        used = rng.sample(range(n), rng.randint(1, n))
        d = {
            "a": [sum(r[f] for f in used) % 2 for r in rows],
            "b": [int(r[used[0]] > 0) for r in rows],
        }
        costs = {f"f{i}": rng.randint(1, 5) for i in range(n)}
        got = e.contract([f"f{i}" for i in range(n)], rows, d, costs)
        joint = list(zip(d["a"], d["b"]))
        good = [
            sum(costs[f"f{i}"] for i in s)
            for k in range(n + 1)
            for s in combinations(range(n), k)
            if len({(tuple(r[i] for i in s), j) for r, j in zip(rows, joint)})
            == len({tuple(r[i] for i in s) for r in rows})
        ]
        assert got["optimal"] and got["cost"] == min(good)


def test_semantic_contract_flags_what_no_field_separates_and_unseen_cells():
    e = engine("semantic_contract")
    out = e.contract(["x"], [[0], [0], [1]], {"t": [0, 1, 1]})
    assert out["inseparable_pairs"] == 1
    rows = [[0, 0], [1, 0]]
    cal = {"rows": [[2, 0], [0, 5], [1, 1]], "decisions": {"t": [1, 1, 1]}}
    c = e.contract(["x", "y"], rows, {"t": [0, 1]}, calibration=cal)["calibration"]
    assert (c["reopened"], c["silent_errors"]) == (1, 1) and c["silent_error_at_most"] > 1 / 3


def test_lesson_wealth_is_a_fair_bet_by_exhaustive_expectation():
    e = engine("skill_lifecycle")
    for n in range(1, 15):
        fair = sum(comb(n, w) * e.wealth(w, n - w) for w in range(n + 1)) / 2**n
        assert fair == pytest.approx(1, abs=1e-9)
    for w, lo in product(
        range(6), repeat=2
    ):  # one-step fairness, so every stopping time is covered
        ahead = (e.wealth(w + 1, lo) + e.wealth(w, lo + 1)) / 2
        assert ahead == pytest.approx(e.wealth(w, lo), rel=1e-9)


def test_lesson_is_promoted_then_retired():
    e = engine("skill_lifecycle")
    out = e.run({"pairs": [[1, 0]] * 20 + [[1, 1]] * 5 + [[0, 1]] * 30})
    assert [x["event"] for x in out["events"]] == ["promoted", "retired"]
    assert not out["use_the_lesson"]
    assert not e.run({"pairs": [[1, 1], [0, 0]] * 50})["events"]


ROWS = [
    {"id": i, "status": s, "team": "A" if i % 2 else "B"}
    for i, s in enumerate(["ok"] * 90 + ["expired"] * 10)
]
ASK = {"success": {"status": ["ok"]}, "unit": "id"}


def test_intent_finds_the_dropped_denominator():
    e = engine("intent_integrity")
    assert e.check(ROWS, ASK, {"rate": 0.9})["verdict"] == "kept"
    bad = e.check(ROWS, ASK, {"rate": 1.0})
    assert bad["verdict"] == "changed"
    assert {
        "change": "population_excludes",
        "field": "status",
        "value": "expired",
        "successes": 90,
        "total": 90,
    } in bad["explained_by"]
    assert e.check(ROWS[:80], ASK, {"rate": 0.9}, missing=20)["verdict"] == "undetermined"
    assert e.check(ROWS[:80], ASK, {"rate": 0.5}, missing=20)["verdict"] == "changed"


def test_intent_undetermined_iff_some_completion_agrees():
    e = engine("intent_integrity")
    rows = [{"s": x} for x in (1, 1, 0)]
    for k, n in ((a, b) for b in range(1, 8) for a in range(b + 1)):
        possible = any(k == 2 + s and n == 3 + m for m in range(3) for s in range(m + 1))
        got = e.check(rows, {"success": {"s": [1]}}, {"successes": k, "total": n}, missing=2)
        assert (got["verdict"] == "undetermined") == possible


def test_certain_stop_never_changes_the_vote():
    e = engine("compute_controller")
    for budget in (1, 2, 3, 5, 7):
        for votes in product("abc", repeat=budget):
            decision, used = e.play(votes)
            assert decision == e.standing(votes)[0] and used <= budget


def test_margin_is_chosen_at_the_first_failure():
    e = engine("compute_controller")
    past = [["a"] * 9] * 100 + [["b", "a", "a", "a", "a", "a", "a", "b", "b"]] * 4
    chosen, tested = e.certify(past, 0.05, 0.05)
    assert chosen == 2 and tested[-1]["margin"] == 1 and tested[-1]["changed"] == 4


def test_epistemic_covers_by_enumeration_under_the_worst_masking():
    e, alpha, n = engine("epistemic_boundary"), 0.1, 6
    for p in (0.1, 0.35, 0.5, 0.8, 0.97):
        for rule in ("hide_failures", "hide_successes", "none"):
            miss = 0.0
            for k in range(n + 1):
                hidden = 0 if rule == "none" else min(3, n - k if rule == "hide_failures" else k)
                s = k - hidden * (rule == "hide_successes")
                f = n - k - hidden * (rule == "hide_failures")
                strata = [{"weight": 1, "successes": s, "failures": f, "missing": hidden}]
                b = e.interval(strata, alpha)
                miss += (
                    comb(n, k)
                    * p**k
                    * (1 - p) ** (n - k)
                    * (not b["low"] - 1e-9 <= p <= b["high"] + 1e-9)
                )
            assert miss <= alpha


def test_epistemic_never_tried_stratum_stays_open():
    e = engine("epistemic_boundary")
    out = e.run(
        {
            "strata": [
                {"weight": 0.7, "successes": 500, "failures": 0, "missing": 0},
                {"weight": 0.3, "successes": 0, "failures": 0, "missing": 0},
            ]
        }
    )
    assert out["buy_next"] == "never_tried" and out["low"] < 0.7 and out["high"] == 1


def total(regimes, start, order):
    x, work = list(start), sum(start)
    for r in order:
        x = [sum(regimes[r][i][j] * x[j] for j in range(len(x))) for i in range(len(x))]
        work += sum(x)
    return work


def test_cascade_equals_exhaustive_search():
    e, rng = engine("cascade"), random.Random(41001)
    for _ in range(80):
        k, r, h = rng.randint(1, 3), rng.randint(1, 3), rng.randint(1, 6)
        regimes = [[[rng.random() * 1.5 for _ in range(k)] for _ in range(k)] for _ in range(r)]
        start = [rng.randint(1, 4) for _ in range(k)]
        got, exact, path = e.worst(regimes, start, h)
        best = max(total(regimes, start, o) for o in product(range(r), repeat=h))
        assert (
            exact
            and got == pytest.approx(best)
            and total(regimes, start, path) == pytest.approx(best)
        )


def test_cascade_merge_is_still_an_upper_bound(monkeypatch):
    e, rng = engine("cascade"), random.Random(7)
    monkeypatch.setattr(e, "KEEP", 1)
    for _ in range(40):
        regimes = [[[rng.random() for _ in range(3)] for _ in range(3)] for _ in range(3)]
        best = max(total(regimes, [1, 1, 1], o) for o in product(range(3), repeat=5))
        assert e.worst(regimes, [1, 1, 1], 5)[0] >= best - 1e-9


def test_alternating_regimes_explode_though_each_dies_out():
    out = host.run(
        "cascade",
        {
            "regimes": [[[0, 4], [0, 0]], [[0, 0], [4, 0]]],
            "start": [1, 1],
            "horizon": 8,
            "limit": 3,
        },
    )
    assert max(out["result"]["each_regime_alone"]) < 4
    assert out["result"]["amplification"] > 1000
    assert 0 < out["result"]["let_through"] < 1


def test_every_s2_brick_answers_through_the_host():
    calls = {
        "semantic_contract": {"fields": ["x"], "rows": [[0], [1]], "decisions": {"t": [0, 1]}},
        "skill_lifecycle": {"pairs": [[1, 0]]},
        "intent_integrity": {"records": ROWS[:3], "question": ASK, "reported": {"rate": 1.0}},
        "compute_controller": {
            "past": [["a", "a", "a"]] * 90,
            "limit": 0.05,
            "delta": 0.05,
            "votes": ["a"],
        },
        "epistemic_boundary": {
            "strata": [{"weight": 1, "successes": 3, "failures": 1, "missing": 1}]
        },
    }
    for name, payload in calls.items():
        assert host.run(name, payload)["receipt"]["brick"] == name
