"""When to stop asking a model again.

The reference is a vote over a fixed budget of samples. Two ways to spend less:

* certain: stop when the remaining samples can no longer change the winner. Nothing to assume, nothing lost.
* certified: stop when the leader is `margin` votes ahead. Margins are tried from the safest to the cheapest on
  complete past votes, each against "the decision changes more often than `limit`" with the exact binomial test, at the
  full level delta, stopping at the first failure. P(chosen margin changes decisions more often than limit) <= delta.
"""

import json
import sys
from math import comb


def standing(votes):
    """(leader, its votes, votes of the runner-up). Ties go to the answer given first."""
    tally = {}
    for v in votes:
        tally[v] = tally.get(v, 0) + 1
    ranked = sorted(tally.items(), key=lambda kv: -kv[1])  # stable: first seen first
    return ranked[0][0], ranked[0][1], ranked[1][1] if len(ranked) > 1 else 0


def stop(votes, budget, margin=None):
    """Return the reason to stop now, or None."""
    if len(votes) >= budget:
        return "budget"
    if not votes:
        return None
    _, first, second = standing(votes)
    if first - second > budget - len(votes):
        return "certain"
    if margin is not None and first - second >= margin:
        return "margin"
    return None


def play(sequence, margin=None):
    """Decision and number of samples when the rule reads a complete sequence in order."""
    n = 0
    while not stop(sequence[:n], len(sequence), margin):
        n += 1
    return standing(sequence[:n])[0], n


def p_value(losses, units, limit):
    return sum(comb(units, k) * limit**k * (1 - limit) ** (units - k) for k in range(losses + 1))


def certify(past, limit, delta):
    if not past or not (0 < limit < 1 and 0 < delta < 1) or len({len(s) for s in past}) != 1:
        raise ValueError("complete_votes_of_equal_length_required")
    budget, chosen, tested = len(past[0]), None, []
    full = [standing(s)[0] for s in past]
    for margin in range(budget, 0, -1):
        runs = [play(s, margin) for s in past]
        changed = sum(d != f for (d, _), f in zip(runs, full))
        p = p_value(changed, len(past), limit)
        tested.append(
            {
                "margin": margin,
                "changed": changed,
                "p": p,
                "mean_samples": sum(n for _, n in runs) / len(runs),
            }
        )
        if p > delta:
            break
        chosen = margin
    return chosen, tested


def run(p):
    past, votes = p["past"], p.get("votes", [])
    chosen, tested = certify(past, p["limit"], p["delta"])
    budget = len(past[0])
    if len(votes) > budget:
        raise ValueError("more_votes_than_the_budget")
    reason = stop(votes, budget, chosen)
    return {
        "budget": budget,
        "certified_margin": chosen,
        "tested": tested,
        "stop": reason is not None,
        "reason": reason,
        "decision": standing(votes)[0] if votes else None,
        "certain_only_mean_samples": sum(play(s)[1] for s in past) / len(past),
        "assumptions": [
            "past_questions_are_independent_draws_of_the_future_questions",
            "the_reference_is_the_full_vote_not_the_truth",
            "answers_are_compared_after_normalisation",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
