"""S4 engines: exact checks by enumeration, and what must be refused."""

import json
import random
from itertools import pairwise, permutations, product
from math import isclose

import pytest
from common import HERE, engine

L, E, P = engine("locate"), engine("equilibrium"), engine("portfolio")


# ---------------------------------------------------------------- locate
@pytest.mark.parametrize("truth", [(), (0,), (1, 3)])
def test_truth_is_excluded_with_probability_at_most_alpha(truth):
    """Every sequence of nine outcomes, groups chosen by the engine from the past: no sampling at all."""
    n, most, detect, noise, alpha = 4, 2, 0.8, 0.2, 0.2
    mask = sum(1 << i for i in truth)

    def risk(state, depth):
        if mask not in state.plausible():
            return 1.0  # excluded once is excluded
        if depth == 0:
            return 0.0
        group, _ = state.next_group(n)
        fail = detect if any(i in truth for i in group) else noise
        total = 0.0
        for failed, p in ((True, fail), (False, 1 - fail)):
            after = L.Locate(n, most, detect, noise, alpha)
            after.belief = state.belief[:]
            after.see(group, failed)
            total += p * risk(after, depth - 1)
        return total

    assert risk(L.Locate(n, most, detect, noise, alpha), 9) <= alpha


def test_sizes_that_fail_too_often_are_avoided():
    flat, steep = (
        L.Locate(12, 2, 0.95, 0.05),
        L.Locate(12, 2, [0.99, 0.97, 0.97, 0.97], [0.01, 0.1, 0.6, 0.9]),
    )
    assert (
        len(flat.next_group(12)[0]) > len(steep.next_group(12)[0])
        and len(steep.next_group(12)[0]) <= 2
    )


def test_rates_by_size_are_used_in_the_belief():
    state = L.Locate(3, 1, [0.9, 0.8], [0.1, 0.3])
    state.see([0, 1], True)
    raw = [w * (0.8 if s & 3 else 0.3) for s, w in zip(state.family, state.start)]
    assert all(isclose(b, r / sum(raw)) for b, r in zip(state.belief, raw))


def test_final_check_confirms_wrongly_with_probability_at_most_alpha():
    """One stale memory among those called fresh, whatever `most` said: all sequences of twelve checks."""
    detect, noise, alpha = 0.8, 0.2, 0.1
    wrong = 0.0
    for checks in product((True, False), repeat=12):
        if L.confirm(checks, detect, noise, alpha) == "yes":
            wrong += detect ** sum(checks) * (1 - detect) ** (12 - sum(checks))
    assert 0 < wrong <= alpha


def test_belief_is_bayes():
    state, rng = L.Locate(5, 2, 0.9, 0.1), random.Random(1)
    past = [(rng.sample(range(5), 2), rng.random() < 0.5) for _ in range(6)]
    for group, failed in past:
        state.see(group, failed)
    direct = []
    for s, w in zip(state.family, state.start):
        for group, failed in past:
            p = 0.9 if any(s >> i & 1 for i in group) else 0.1
            w *= p if failed else 1 - p
        direct.append(w)
    assert all(isclose(b, d / sum(direct)) for b, d in zip(state.belief, direct))


def test_first_item_of_the_group_is_the_most_informative_alone():
    state = L.Locate(6, 2, 0.95, 0.05)
    state.see([0, 1], True)
    group, info = state.next_group(1)
    assert group[0] in (0, 1) and 0 < info < 1


def test_locate_refuses_what_it_cannot_do():
    for n, most, detect, noise in (
        (60, 4, 0.9, 0.1),
        (5, 6, 0.9, 0.1),
        (5, 1, 0.1, 0.9),
        (5, 1, 1.0, 0.1),
    ):
        with pytest.raises(ValueError):
            L.Locate(n, most, detect, noise)


# ---------------------------------------------------------------- equilibrium
def curves():
    rng = random.Random(2)
    for _ in range(60):
        yield [(q / 5, rng.random()) for q in range(6)]


def test_resting_points_solve_the_equation():
    for c in curves():
        for v in (0.0, 0.1, 0.5):
            for q, _ in E.resting(c, v):
                assert isclose(v + (1 - v) * E.line(c, q), q, abs_tol=1e-9)


def test_end_matches_a_slow_walk():
    for c in curves():
        for v, start in product((0.05, 0.3), (0.0, 0.35, 1.0)):
            q = start
            for _ in range(20000):
                q += 0.01 * (v + (1 - v) * E.line(c, q) - q)
            assert isclose(q, E.settle_at(c, v, start), abs_tol=1e-3)


def test_more_verification_never_hurts_and_least_is_least():
    for c in list(curves())[:20]:
        ends = [E.settle_at(c, v / 50, 0.3) for v in range(51)]
        assert all(a <= b + 1e-9 for a, b in pairwise(ends))
        v = E.least(c, 0.3, 0.8)
        assert E.settle_at(c, v, 0.3) >= 0.8 and (v == 0 or E.settle_at(c, v - 0.001, 0.3) < 0.8)


def test_steep_curve_has_two_ends():
    steep = [(0, 0.05), (0.4, 0.1), (0.6, 0.9), (1, 0.95)]
    assert E.settle_at(steep, 0, 1.0) > 0.9 and E.settle_at(steep, 0, 0.2) < 0.1
    assert sum(s for _, s in E.resting(steep, 0)) == 2


# ---------------------------------------------------------------- portfolio
def cost_until_the_end(rate, cost, order):
    """Mean cost paid until success, or until the list is exhausted."""
    tasks = next(iter(rate.values()))
    total = 0.0
    for t in tasks:
        left = 1.0
        for a in order:
            total += left * cost[a]
            left *= 1 - rate[a][t]
    return total / len(tasks)


def test_greedy_is_within_four_times_the_best_order():
    rng = random.Random(3)
    for _ in range(60):
        rate = {a: {t: float(rng.random() < 0.35) for t in range(8)} for a in "abcde"}
        for t in range(8):
            rate[rng.choice("abcde")][t] = 1.0  # every task has an agent that solves it
        cost = {a: rng.uniform(0.5, 5) for a in "abcde"}
        order, seen = P.plan(rate, cost, 5)[0], []
        for a in order:
            if a not in seen:
                seen.append(a)
        seen += [a for a in "abcde" if a not in seen]
        best = min(cost_until_the_end(rate, cost, o) for o in permutations("abcde"))
        assert cost_until_the_end(rate, cost, seen) <= 4 * best + 1e-9


def test_portfolio_prefers_the_agent_that_fails_elsewhere():
    log = [{"agent": a, "task": t, "y": int(t in good)} for a, good in (("strong", range(6)), ("twin", range(6)), ("other", range(6, 10))) for t in range(10) for _ in range(5)]  # fmt: skip
    assert P.run({"log": log, "attempts": 2})["order"][1] == "other"


@pytest.mark.parametrize("name", ["locate", "equilibrium", "portfolio"])
def test_examples_of_the_pages_run(name):
    page = json.loads((HERE / "bricks" / name / "lab.json").read_text("utf-8"))
    for example in page["examples"]:
        out = json.loads(json.dumps(engine(name).run(example["payload"])))
        assert out["assumptions"]


def test_swapped_codes_leave_every_inner_signal_unchanged():
    """MATHS.md, why no third law: a memory with two meanings swapped looks as healthy as a right one."""
    from collections import Counter

    def live(rename, seed):
        rng = random.Random(seed)
        truth = [rng.randrange(4) for _ in range(120)]
        near = [rng.sample(range(120), 120) for _ in truth]
        stored, signals, answers = {i: rename[truth[i]] for i in range(20)}, [], []
        for t in range(20, 120):
            kept = [j for j in near[t] if j in stored][:5]
            votes = Counter(stored[j] for j in kept)
            top = max(votes.values())
            said = next(stored[j] for j in kept if votes[stored[j]] == top)
            signals.append((tuple(kept), top, tuple(j for j in kept if stored[j] == said)))
            answers.append(said)
            stored[t] = said
        return signals, answers

    for seed in range(20):
        swap = [1, 0, 2, 3]
        plain, right = live([0, 1, 2, 3], seed)
        other, wrong = live(swap, seed)
        assert plain == other and [swap[a] for a in right] == wrong and right != wrong
