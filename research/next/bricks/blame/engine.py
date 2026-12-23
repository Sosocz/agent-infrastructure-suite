"""Locate the decisive step of a failed run by counterfactual replays that are themselves random.

Two methods. `crossing` needs no success rate and no monotonicity. `bayes` is cheaper and needs both.

crossing. Let p(t) be the success rate of a replay that keeps the first t steps. Step s is a crossing when
p(s - 1) > c > p(s): keeping it turns a run that mostly succeeds into one that mostly fails. If a full rerun beats c,
a crossing exists between 0 and T, whatever the shape of p, because the failed run itself has p(T) = 0. The search
narrows (lo, hi] with lo shown above c and hi shown below c. Each point t carries two e-processes, one against
p(t) <= c and one against p(t) >= c, mixtures of likelihood ratios to c. They stay valid under any adaptive choice of
points and any stopping time (Ville). A side is settled at e >= (T + 1) / delta, so by a union bound over the T points
that can be replayed
P(the returned step is not a crossing) <= delta. When rates sit near c the search never settles and says so.
Several crossings may exist (an error repaired, then another one). The step returned is one of them, not the first.

bayes.
Replaying from step t keeps the first t steps and regenerates the rest. If the decisive error is step s, the replay
succeeds with probability at least `high` when t < s (the error is not in the prefix) and at most `low` when t >= s.
Bayesian search over s in 1..T, uniform prior: replay at the posterior median, update, stop when one step holds
1 - delta of the posterior. If the success rates are exactly `high` and `low`, the expected error at stopping is at
most delta. A self-repaired error breaks the monotone assumption: see bench_blame.py for the counter-example.
"""

import json
import sys
from functools import cache
from math import exp, log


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


@cache
def evidence(successes, failures, c, grid=16):
    """log e-values against p <= c, then against p >= c."""

    def mix(points):
        logs = [successes * log(p / c) + failures * log((1 - p) / (1 - c)) for p in points]
        top = max(logs)
        return top + log(sum(exp(x - top) for x in logs) / len(logs))

    above = [c + (1 - c) * (i + 0.5) / grid for i in range(grid)]
    below = [c * (i + 0.5) / grid for i in range(grid)]
    return mix(above), mix(below)


class Crossing:
    """`guess` only orders the search. A bad guess costs replays, never validity."""

    def __init__(self, steps, delta, c=0.5, guess=(0.8, 0.2)):
        if not (0 < c < 1 and 0 < delta < 1 and steps >= 1):
            raise ValueError("invalid_request")
        self.steps, self.c, self.guess, self.bar = steps, c, guess, log((steps + 1) / delta)
        self.seen, self.mass = {}, [1 / steps] * steps
        self.lo, self.hi = 0, steps
        self.rerun = None  # what the full rerun showed: True above c, False below, None not settled

    def add(self, t, success):
        if not 0 <= t < self.steps:
            raise ValueError("invalid_replay_point")
        won, lost = self.seen.get(t, (0, 0))
        won, lost = self.seen[t] = (won + bool(success), lost + (not success))
        high, low = self.guess if success else (1 - g for g in self.guess)
        mass = [m * (high if t < s else low) for s, m in enumerate(self.mass, 1)]
        total = sum(mass)
        self.mass = [m / total for m in mass]
        up, down = evidence(won, lost, self.c)
        if t == 0:
            if self.rerun is None and max(up, down) >= self.bar:
                self.rerun = up >= self.bar
        elif self.lo < t < self.hi:
            if up >= self.bar:
                self.lo = t
            elif down >= self.bar:
                self.hi = t

    def state(self):
        lo, hi = self.lo, self.hi
        if not lo and self.rerun is False:
            return {"step": None, "reason": "a_full_rerun_also_fails", "replay_from": None}
        if hi - lo == 1:
            if lo or self.rerun:
                return {"step": hi, "reason": None, "replay_from": None}
            return {"step": None, "reason": "searching", "replay_from": 0}
        window = [m + 1e-12 for m in self.mass[lo:hi]]  # candidate steps lo + 1 .. hi
        window = [m / sum(window) for m in window]
        top = max(range(len(window)), key=window.__getitem__)
        if window[top] < 0.8:
            t = lo + next_point(window)
        else:  # one candidate stands out: settle its two sides
            s = lo + top + 1
            t = min(
                (t for t in (s - 1, s) if lo < t < hi), key=lambda t: sum(self.seen.get(t, (0, 0)))
            )
        return {"step": None, "reason": "searching", "replay_from": t}


def crossing(steps, delta, replays, c=0.5):
    search = Crossing(steps, delta, c)
    for t, success in replays:
        search.add(t, success)
    return search.state()


def run(payload):
    if payload.get("method") == "crossing":
        return crossing(
            payload["steps"], payload["delta"], payload["replays"], payload.get("threshold", 0.5)
        ) | {
            "assumptions": [
                "independent_replays",
                "the_recorded_run_failed",
                "result_is_one_crossing_not_the_first",
            ]
        }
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
