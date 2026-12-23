"""Locate the decisive step of a failed run by counterfactual replays that are themselves random.

Replaying from step t keeps the first t steps and regenerates the rest. If the decisive error is step s, the replay
succeeds with probability at least `high` when t < s (the error is not in the prefix) and at most `low` when t >= s.
Bayesian search over s in 1..T, uniform prior: replay at the posterior median, update, stop when one step holds
1 - delta of the posterior. If the success rates are exactly `high` and `low`, the expected error at stopping is at
most delta. A self-repaired error breaks the monotone assumption: see bench_blame.py for the counter-example.
"""

import json
import sys


def posterior(steps, high, low, replays):
    mass = [1.0] * steps  # mass[s - 1]
    for t, success in replays:
        for s in range(1, steps + 1):
            p = high if t < s else low
            mass[s - 1] *= p if success else 1 - p
        total = sum(mass)
        mass = [m / total for m in mass]
    total = sum(mass)
    return [m / total for m in mass]


def next_point(mass):
    """Replay point whose two outcomes are most balanced."""
    acc, best = 0.0, (2.0, 1)
    for t in range(1, len(mass)):
        acc += mass[t - 1]
        best = min(best, (abs(acc - 0.5), t))
    return best[1]


def decide(steps, high, low, delta, replays):
    if not (0 < low < high < 1 and 0 < delta < 1 and steps >= 2):
        raise ValueError("invalid_request")
    mass = posterior(steps, high, low, replays)
    top = max(range(steps), key=mass.__getitem__)
    if mass[top] >= 1 - delta:
        return {"step": top + 1, "confidence": mass[top], "replay_from": None}
    return {"step": None, "confidence": mass[top], "replay_from": next_point(mass)}


def run(payload):
    return decide(
        payload["steps"], payload["high"], payload["low"], payload["delta"], payload["replays"]
    ) | {
        "assumptions": [
            "one_decisive_step",
            "success_after_replay_is_monotone_in_the_kept_prefix",
            "declared_high_and_low_success_rates",
            "independent_replays",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
