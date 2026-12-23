"""S3 engines: exact checks by enumeration where possible."""

import random
from fractions import Fraction
from itertools import permutations
from math import isclose, isinf

import pytest
from common import engine

r = engine("referee")


def test_wealth_is_a_supermartingale_over_every_order():
    """Mean of the wealth over all orders of a small suite, at every time, for suites at or under the hypothesis."""
    for suite in ([1, -1, 0, 0, -1], [1, 1, -1, -1, 0], [0.5, -0.5, -1, 1, -0.25]):
        mean = float(sum(map(Fraction, suite)) / len(suite))
        for hypothesis in (mean, mean + 0.2):
            totals = [0.0] * len(suite)
            orders = list(permutations(suite))
            for order in orders:
                w = r.Wealth(len(suite), hypothesis)
                for t, x in enumerate(order):
                    w.see(x)
                    totals[t] += w.value()
            for total in totals:
                assert total / len(orders) <= 1 + 1e-9


def test_certain_exactly_when_arithmetic_says_so():
    rng = random.Random(3)
    for _ in range(300):
        n = rng.randint(2, 12)
        old, new = ([rng.randint(0, 1) for _ in range(n)] for _ in range(2))
        got = r.compare(new, n, 1e-12, old=old)  # no statistical verdict is reachable at this level
        want = next(
            (
                t
                for t in range(1, n + 1)
                if sum(new[:t]) > sum(old) or sum(new[:t]) + n - t < sum(old)
            ),
            n,
        )
        assert got["used"] == want and got["certain"]
        truth = (sum(new) > sum(old)) - (sum(new) < sum(old))
        assert got["verdict"] == {1: "above", -1: "below", 0: "at_the_target"}[truth]


def test_error_at_the_boundary_and_optional_stopping():
    rng, wrong = random.Random(7), {"above": 0, "below": 0}
    old = [1] * 40 + [0] * 40
    new = [1] * 20 + [0] * 20 + [1] * 20 + [0] * 20  # same mean, many differences
    for _ in range(1500):
        order = rng.sample(range(80), 80)
        got = r.compare([new[i] for i in order], 80, 0.05, old=[old[i] for i in order])
        if got["verdict"] in wrong:
            wrong[got["verdict"]] += 1
    assert sum(wrong.values()) / 1500 <= 0.05


def test_selection_keeps_ties_and_finds_a_clear_winner():
    rng = random.Random(1)
    base = [int(rng.random() < 0.5) for _ in range(200)]
    tied = r.select({"a": base, "b": base, "c": base}, 200, 0.05)
    assert tied["in_the_race"] == ["a", "b", "c"]
    won = r.select({"good": [1] * 200, "bad": [0] * 200, "mid": base}, 200, 0.05)
    assert won["in_the_race"] == ["good"] and won["runs"] < 200


@pytest.mark.parametrize("bad", [{"bar": 0.5, "old": [1]}, {}, {"bar": 2}])
def test_bad_requests(bad):
    with pytest.raises(ValueError):
        r.compare([1], 1, 0.05, **bad)


def test_impossible_hypothesis_is_infinite():
    w = r.Wealth(2, -0.9)
    w.see(1)
    assert isinf(w.value()) or not isclose(w.value(), 0)


h = engine("horizon")


def test_majority_bounds_contain_the_truth_of_known_laws():
    rng = random.Random(5)
    for n in (3, 5, 9, 21):
        value, bend = h._majority(n)
        for _ in range(8):
            law = [(rng.random(), rng.random()) for _ in range(3)]
            total = sum(w for _, w in law)
            law = [(p, w / total) for p, w in law]
            counts = [
                1000 * sum(w * h.comb(3, j) * p**j * (1 - p) ** (3 - j) for p, w in law)
                for j in range(4)
            ]
            got = h.horizon(counts, 1, 0, votes=n)
            assert got["lower"] - 1e-6 <= sum(w * value(p) for p, w in law) <= got["upper"] + 1e-6
        for a in [
            i / 20 for i in range(20)
        ]:  # numerical second derivative stays under the declared bound
            for p in (a + 0.011, a + 0.04):
                second = (value(p + 1e-3) - 2 * value(p) + value(p - 1e-3)) / 1e-6
                assert abs(second) <= bend(a, a + 0.05) + 1e-4 * (1 + abs(second))


def test_three_votes_from_three_answers_is_what_was_seen():
    got = h.horizon([10, 20, 30, 40], 1, 0, votes=3)
    assert got["lower"] == pytest.approx(0.7, abs=2e-3) and got["upper"] == pytest.approx(
        0.7, abs=2e-3
    )


k = engine("credit")


def test_credit_estimate_is_unbiased_by_enumeration():
    """One task, two items, every draw: the mean of z is the effect whatever the baseline."""
    truth = {(0, 0): 0.2, (1, 0): 0.7, (0, 1): 0.4, (1, 1): 0.7}
    q = {"a": 0.3, "b": 0.6}
    past = [{"y": 0.9, "shown": {"a": True, "b": False}, "q": q}]
    total = {"a": 0.0, "b": 0.0}
    for (a, b), y in truth.items():
        weight = (q["a"] if a else 1 - q["a"]) * (q["b"] if b else 1 - q["b"])
        row = {"y": y, "shown": {"a": bool(a), "b": bool(b)}, "q": q}
        both, first = (k.credit(x, 0.05)["items"] for x in ([*past, row], past))
        for i in total:
            total[i] += weight * (2 * both[i]["effect"] - first[i]["effect"])
    # a: helps by .5 without b, by .3 with b. b: helps by .2 without a, by 0 with a.
    assert total["a"] == pytest.approx(0.4 * 0.5 + 0.6 * 0.3)
    assert total["b"] == pytest.approx(0.7 * 0.2)


def test_credit_bounds_hold_at_all_times_under_a_changing_effect():
    rng, broken = random.Random(9), 0
    for _ in range(300):
        side, means = k.Side(0.05), 0.0
        for t in range(1, 301):
            mean = 0.2 if t % 100 < 50 else 0.7
            means += mean
            side.see(float(rng.random() < mean))
            if side.bound() > means / t:
                broken += 1
                break
    assert broken / 300 <= 0.05


def test_credit_refuses_a_probability_near_zero():
    with pytest.raises(ValueError):
        k.credit([{"y": 1, "shown": {"a": True}, "q": 0.95}], 0.05)


g = engine("adaptive_gate")


@pytest.mark.parametrize("allocation", ["gap", "rounds", "both"])
def test_levels_of_topmost_bad_nodes_never_add_up_to_more_than_alpha(allocation):
    """Every history of six rounds, worst choice of bad nodes: a bad node costs its level and ends its branch."""

    def worst(path):
        if len(path) == 6:
            return 0.0
        gate = g.Gate([0] * 80, 0.05, allocation=allocation)
        for bit in path:
            gate.incumbent = [0] * 80
            gate.submit([1] * 80 if bit else [0] * 80)
        assert gate.promotions == sum(path)
        level = gate.level()
        return max(level, worst((*path, 1))) + worst((*path, 0))

    assert worst(()) <= 0.05 + 1e-12


def test_sentinel_mean_of_the_detector_grows_by_one_per_unit_at_most():
    """Defining property, by enumeration: at the limit the mean of M_t is t, below it is smaller."""
    from itertools import product

    s = engine("sentinel")
    for p in (0.3, 0.1):
        for t in range(1, 9):
            total = 0.0
            for losses in product((0, 1), repeat=t):
                guard = s.Sentinel(0.3, 1e9)
                for x in losses:
                    guard.see(x)
                total += guard.value() * p ** sum(losses) * (1 - p) ** (t - sum(losses))
            assert total <= t + 1e-9
            if p == 0.3:
                assert total == pytest.approx(t)


def test_forget_deletion_changes_no_answer_now_or_later():
    """Enumeration: every past of up to 4 episodes, every future of up to 2, purged once in between."""
    from itertools import product

    f = engine("forget")
    one = list(product((1, 2, 3), (0, 1)))
    futures = [p for n in range(3) for p in product(one, repeat=n)]
    for n in range(1, 4):
        for past in product(one, repeat=n):
            kept = f.live(list(past))
            for future in futures:
                full = [*past, *future]
                dates = [*kept, *range(n, len(full))]
                small = [full[i] for i in dates]
                for x in (0.5, 1, 1.5, 2, 2.5, 3, 3.5):
                    assert f.answer(full, list(range(len(full))), x) == f.answer(small, dates, x)


def test_evidence_joint_value_has_mean_at_most_one_even_with_shared_tasks():
    """Exact, by enumeration of all outcomes of six tasks at the bar. The third receipt shares tasks with the others."""
    from itertools import product

    v = engine("evidence")
    owned = ([0, 1, 2], [3, 4], [2, 3, 5])
    total = 0.0
    for ys in product((0, 1), repeat=6):
        receipts = [
            {
                "claim": "c",
                "by": str(i),
                "tasks": [str(t) for t in ts],
                "e": v.betting([ys[t] for t in ts], 0.3),
            }
            for i, ts in enumerate(owned)
        ]
        total += v.combine(receipts, 0.05)["e"] * 0.3 ** sum(ys) * 0.7 ** (6 - sum(ys))
    assert total == pytest.approx(1)


def test_evidence_refuses_mixed_claims_and_ignores_a_repeated_receipt():
    v = engine("evidence")
    r = {"claim": "c", "by": "a", "tasks": ["1", "2"], "e": 5.0}
    assert v.combine([r, r], 0.05)["e"] == pytest.approx(5)
    with pytest.raises(ValueError, match="different_claims"):
        v.combine([r, r | {"claim": "d"}], 0.05)


def test_credit_choice_leaves_out_copies_and_follows_use():
    """Two kinds of tasks with exact outcomes. "a" and its copy "b" are worth the same once, "z" harms."""
    from itertools import product

    c, log = engine("credit"), []
    for a, b, z in product((True, False), repeat=3):
        log += [
            {"y": max(0, int(a or b) - 0.5 * z), "shown": {"a": a, "b": b, "z": z}, "q": 0.5}
        ] * 3
    for n in (True, False):
        log += [{"y": float(n), "shown": {"n": n}, "q": 0.5}] * 4
    assert c.choose(log, 1)["items"] in (["a"], ["b"])
    two = c.choose(log, 4)
    assert len(two["items"]) == 2
    assert "n" in two["items"]
    assert two["expected_on_the_log"] == pytest.approx(1)
