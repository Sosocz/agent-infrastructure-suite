"""Is it still worth measuring? Certain verdicts on a sum of bounded items, under a budget.

Each item has a value known to lie in [low, high] and a whole-number cost to observe it. The question is
whether the sum reaches `threshold`. The verdict is certain when both ends of the sum agree. Otherwise the
engine asks what the most favourable affordable answers could give. If even those settle nothing, stop.

The stopping idea is Theorem 3 of Bhargavi and Kurni, arXiv 2612.31172, and curtailed sampling before it.
Nothing here is statistical: no assumption on the order of the items or on how they were chosen.
"""

import json
import sys
from fractions import Fraction

MAX_ITEMS, MAX_BUDGET = 5000, 20000


def exact(x):
    return Fraction(str(x))


def best(gains, costs, budget):
    """Largest total gain within the budget, and one set of items that gives it. Exact 0/1 knapsack."""
    items = [i for i, g in enumerate(gains) if g > 0]
    if sum(costs[i] for i in items) <= budget:
        return sum((gains[i] for i in items), Fraction(0)), items
    if len({costs[i] for i in items}) == 1:
        take = sorted(items, key=lambda i: -gains[i])[: budget // costs[items[0]]]
        return sum((gains[i] for i in take), Fraction(0)), sorted(take)
    if len(items) * budget > 2_000_000:
        raise ValueError("too large for unequal costs")
    top, kept = [Fraction(0)] * (budget + 1), []
    for i in items:
        row = bytearray(budget + 1)
        for b in range(budget, costs[i] - 1, -1):
            if top[b - costs[i]] + gains[i] > top[b]:
                top[b], row[b] = top[b - costs[i]] + gains[i], 1
        kept.append(row)
    b, take = budget, []
    for i, row in zip(reversed(items), reversed(kept)):
        if row[b]:
            take.append(i)
            b -= costs[i]
    return top[budget], sorted(take)


def settle(items, threshold, budget):
    low, high = [exact(i["low"]) for i in items], [exact(i["high"]) for i in items]
    costs = [i.get("cost", 1) for i in items]
    if (
        not items
        or len(items) > MAX_ITEMS
        or type(budget) is not int
        or not 0 <= budget <= MAX_BUDGET
    ):
        raise ValueError("bad size")
    if any(a > b for a, b in zip(low, high)) or any(type(c) is not int or c < 1 for c in costs):
        raise ValueError("bad item")
    goal, least, most = exact(threshold), sum(low), sum(high)
    verdict = "reached" if least >= goal else "not_reached" if most < goal else "open"
    gains = [b - a for a, b in zip(low, high)]
    gain, chosen = best(gains, costs, budget)
    can_reach, can_fail = least + gain >= goal, most - gain < goal
    return {
        "verdict": verdict,
        "at_least": float(least),
        "at_most": float(most),
        "can_still_reach": can_reach,
        "can_still_fail": can_fail,
        "stop": verdict != "open" or not (can_reach or can_fail),
        "reason": "verdict certain"
        if verdict != "open"
        else "worth measuring"
        if can_reach or can_fail
        else "out of reach with this budget",
        "most_useful": [] if verdict != "open" or not (can_reach or can_fail) else chosen[:50],
        "assumptions": [
            "each_value_stays_within_its_bounds",
            "the_list_of_items_is_the_whole_question",
        ],
    }


def run(payload):
    return settle(payload["items"], payload["threshold"], payload["budget"])


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
