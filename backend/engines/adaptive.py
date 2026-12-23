"""R11 (experimental): adaptive choice of the next inspection, minimum expected cost.

The planner only ORDERS inspections. Its probabilities never accept or reject anything: the verdict
is the deterministic bound rule (lower >= required -> pass, upper < required -> fail, a failed critical
obligation -> fail). Hypotheses: independent binary outcomes with known probabilities in (0, 1),
fixed positive costs, exact checks. No shared costs, prerequisites, inconclusive checks or deadlines.

Methods, chosen automatically when their hypotheses hold:
- ``k_of_n``: unit weights, no unresolved critical obligation. Known optimal polynomial strategy for
  k-of-n testing (Ben-Dov 1981; Salloum & Breuer; Chang, Shi & Fuchs 1990): test an unknown item that is
  among the ``a`` cheapest by c/p and among the ``b`` cheapest by c/(1-p), where ``a`` successes or
  ``b`` failures still decide. The two sets intersect because a + b = m + 1 > m (m unknown items).
- ``dp``: exact Bellman recursion over the 3^n states, for small instances only.
- ``limit``: neither applies within ``max_states``. The caller keeps its non-adaptive plan (R1);
  no heuristic without a guarantee is substituted.
"""

from collections.abc import Mapping
from fractions import Fraction
from math import ceil

EXPERIMENTAL = True
DP_STATE_LIMIT = 250_000


class AdaptiveLimit(ValueError):
    pass


def _fraction(value):
    # str() first: floats keep their decimal spelling, booleans ("True") are refused by Fraction.
    return value if isinstance(value, Fraction) else Fraction(str(value))


def required_weight(weights: Mapping, target) -> int:
    """Smallest integer weight whose share reaches ``target`` (same rule as coverage.threshold)."""
    target = _fraction(target)
    if not 0 <= target <= 1:
        raise ValueError("invalid_target")
    return ceil(target * sum(weights.values()))


def _validate(weights, costs, probs, required, state, critical):
    items = list(weights)
    if (
        not items
        or set(costs) != set(items)
        or set(probs) != set(items)
        or any(type(w) is not int or w <= 0 for w in weights.values())
        or type(required) is not int
        or required < 0
        or not set(state) <= set(items)
        or any(type(v) is not bool for v in state.values())
        or not set(critical) <= set(items)
    ):
        raise ValueError("invalid_adaptive_input")
    c = {i: _fraction(costs[i]) for i in items}
    p = {i: _fraction(probs[i]) for i in items}
    if any(v <= 0 for v in c.values()) or any(not 0 < v < 1 for v in p.values()):
        raise ValueError("invalid_adaptive_input")
    return items, c, p


def verdict(weights: Mapping, required: int, state: Mapping, critical=()):
    """Deterministic verdict from observed facts only, or None while undecided."""
    critical = tuple(critical)
    lo = sum(w for i, w in weights.items() if state.get(i) is True)
    hi = sum(w for i, w in weights.items() if state.get(i) is not False)
    if any(state.get(i) is False for i in critical) or hi < required:
        return "fail"
    if lo >= required and all(state.get(i) is True for i in critical):
        return "pass"
    return None


def _k_of_n(items, c, p, weights, required, state):
    unknown = [i for i in items if i not in state]
    position = {i: k for k, i in enumerate(items)}
    lo = sum(weights[i] for i in items if state.get(i) is True)
    a = required - lo
    b = len(unknown) - a + 1
    by_success = sorted(unknown, key=lambda i: (c[i] / p[i], position[i]))[:a]
    by_failure = set(sorted(unknown, key=lambda i: (c[i] / (1 - p[i]), position[i]))[:b])
    return next(i for i in by_success if i in by_failure)


def _dp(items, c, p, weights, required, critical, state, max_states):
    memo = {}
    index = {i: k for k, i in enumerate(items)}
    crit = frozenset(index[i] for i in critical)
    w = [weights[i] for i in items]
    cs = [c[i] for i in items]
    ps = [p[i] for i in items]

    def solve(s, lo, hi):
        if any(s[k] == 0 for k in crit) or hi < required:
            return Fraction(0), None
        if lo >= required and all(s[k] == 1 for k in crit):
            return Fraction(0), None
        if s in memo:
            return memo[s]
        if len(memo) >= max_states:
            raise AdaptiveLimit("adaptive_limit")
        best = None
        for k, x in enumerate(s):
            if x != -1:
                continue
            good = solve(s[:k] + (1,) + s[k + 1 :], lo + w[k], hi)[0]
            bad = solve(s[:k] + (0,) + s[k + 1 :], lo, hi - w[k])[0]
            value = cs[k] + ps[k] * good + (1 - ps[k]) * bad
            if best is None or value < best[0]:
                best = (value, k)
        memo[s] = best
        return best

    start = tuple(-1 if i not in state else int(state[i]) for i in items)
    lo = sum(w[k] for k, x in enumerate(start) if x == 1)
    hi = sum(w[k] for k, x in enumerate(start) if x != 0)
    value, k = solve(start, lo, hi)
    return value, items[k], len(memo)


def next_inspection(
    weights: Mapping,
    costs: Mapping,
    probs: Mapping,
    required: int,
    *,
    state: Mapping | None = None,
    critical=(),
    max_states: int = DP_STATE_LIMIT,
) -> dict:
    critical = tuple(critical)
    state = dict(state or {})
    items, c, p = _validate(weights, costs, probs, required, state, critical)
    decided = verdict(weights, required, state, critical)
    base = {"verdict": decided, "next": None, "expected_cost": None, "states": 0}
    if decided is not None:
        return {**base, "method": "decided"}
    unknown = [i for i in items if i not in state]
    if all(weights[i] == 1 for i in unknown) and all(state.get(i) is True for i in critical):
        return {**base, "method": "k_of_n", "next": _k_of_n(items, c, p, weights, required, state)}
    try:
        value, item, states = _dp(items, c, p, weights, required, critical, state, max_states)
    except (AdaptiveLimit, RecursionError):
        return {**base, "method": "limit"}
    return {
        **base,
        "method": "dp",
        "next": item,
        "expected_cost": {"num": str(value.numerator), "den": str(value.denominator)},
        "states": states,
    }


def policy_cost(weights, costs, probs, required, policy, *, critical=(), state=None) -> Fraction:
    """Exact expected cost of any policy (state -> item). Exponential: small instances only."""
    critical = tuple(critical)
    state = dict(state or {})
    _, c, p = _validate(weights, costs, probs, required, state, critical)

    def run(s):
        if verdict(weights, required, s, critical) is not None:
            return Fraction(0)
        i = policy(s)
        if i in s:
            raise ValueError("policy_repeats_item")
        return c[i] + p[i] * run({**s, i: True}) + (1 - p[i]) * run({**s, i: False})

    return run(state)


def adaptive_policy(weights, costs, probs, required, *, critical=(), max_states=DP_STATE_LIMIT):
    """Policy function backed by next_inspection, for simulations and policy_cost."""

    critical = tuple(critical)

    def policy(state):
        step = next_inspection(
            weights, costs, probs, required, state=state, critical=critical, max_states=max_states
        )
        if step["next"] is None:
            raise AdaptiveLimit(step["method"])
        return step["next"]

    return policy
