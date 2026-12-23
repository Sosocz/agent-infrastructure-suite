"""One referee for evaluations: which verdicts do the runs seen so far allow, and is one more run needed?

A finite suite of N tasks is run in a uniformly random order, without replacement. Each score lies in [0, 1]. The
referee compares the mean over the whole suite with a bar, or with the known mean of an older version.

Evidence. For "the mean is at most m", the wealth  prod (1 + b (x_t - m_t))  is a nonnegative supermartingale, where
m_t = (N m - x_1 - ... - x_{t-1}) / (N - t + 1) is the mean that the tasks still to come would need (Waudby-Smith and
Ramdas 2020, betting without replacement). Several bet sizes b are averaged. By Ville's inequality, reaching 1/alpha
has probability at most alpha, whenever one looks and stops. When m_t leaves [-1, 1] the hypothesis is impossible, not
unlikely: the verdict is certain. Curtailed sampling is that limit case.

Several configurations are run on the same tasks. A configuration is removed when another one beats it at level
alpha / (K - 1). The truly best one is then removed with probability at most alpha.
"""

import json
import math
import sys

BETS = (0.05, 0.1, 0.2, 0.35, 0.5, 0.7, 0.9)


class Wealth:
    """Evidence against "the mean over the suite is at most `mean`". Mirror the values for "at least"."""

    def __init__(self, size, mean):
        self.left, self.owed = size, size * mean
        self.logs = [0.0] * len(BETS)
        self.certain = self.owed < -size

    def see(self, x):
        need = self.owed / self.left
        self.left -= 1
        self.owed -= x
        if self.certain:
            return
        # need is in [-1, 1] on every law that satisfies the hypothesis, so the stake stays affordable.
        if need < -1 - 1e-12:
            self.certain = True
            return
        for i, b in enumerate(BETS):
            stake = b / (1 + need) if need > -1 + 1e-12 else 0.0
            gain = 1 + stake * (x - need)
            self.logs[i] = self.logs[i] + math.log(gain) if gain > 0 else -math.inf
        # What is left cannot be as low as the hypothesis needs.
        if self.owed < -self.left - 1e-9:
            self.certain = True

    def value(self):
        if self.certain:
            return math.inf
        top = max(self.logs)
        if top == -math.inf:
            return 0.0
        return math.exp(min(700.0, top)) * sum(math.exp(x - top) for x in self.logs) / len(BETS)


def compare(new, size, alpha, bar=None, old=None, margin=0.0, history=None):
    """Is the mean of `new` over the suite above or below the target? A wrong verdict has probability <= alpha.

    The target is `bar`, or the mean of `old` plus `margin`. `old` holds the known scores of all tasks, in the order
    drawn. Two wealths are then averaged, on the scores and on the paired differences: the first becomes certain
    sooner, the second is less noisy. An average of supermartingales is one, so no choice has to be made.

    `history` may add a third one: a score expected for each task, for instance the mean of earlier agents, fixed
    before the first run. A wrong expectation makes the referee slower, never wrong.
    """
    if (
        (bar is None) == (old is None)
        or not 1 <= len(new) <= size
        or not 0 < alpha < 1
        or (old and len(old) != size)
    ):
        raise ValueError("invalid_request")
    if history and len(history) != size:
        raise ValueError("invalid_request")
    if any(not 0 <= x <= 1 for x in [*new, *(old or [bar]), *(history or [])]):
        raise ValueError("scores_between_0_and_1")
    target = bar if old is None else math.fsum(old) / size + margin
    views = [([2 * x - 1 for x in new], 2 * target - 1)]
    if old:
        views.append(([x - y for x, y in zip(new, old)], margin))
    if history:
        views.append(([x - y for x, y in zip(new, history)], target - math.fsum(history) / size))
    above = [Wealth(size, m) for _, m in views]
    below = [Wealth(size, -m) for _, m in views]
    path, verdict, certain = [], "open", False
    for t in range(len(new)):
        for (values, _), up, down in zip(views, above, below):
            up.see(values[t])
            down.see(-values[t])
        high, low = (sum(w.value() for w in side) / len(side) for side in (above, below))
        path.append(min(max(high, low) * alpha / 2, 1.0))  # 1: enough evidence for a verdict
        if max(high, low) >= 2 / alpha:  # half of alpha for each direction
            verdict, certain = ("above" if high >= low else "below"), math.isinf(max(high, low))
            break
    if verdict == "open" and len(new) == size:
        verdict, certain = "at_the_target", True
    return {
        "verdict": verdict,
        "certain": certain,
        "used": len(path),
        "stop": verdict != "open",
        "evidence_above": min(high, 1e300),
        "evidence_below": min(low, 1e300),
        "target": target,
        "path": path,
    }


def select(table, size, alpha):
    """table[c][t]: score in [0, 1] of configuration c on the t-th task drawn. Returns who is still in the race."""
    names = sorted(table)
    seen = {len(table[c]) for c in names}
    if (
        len(names) < 2
        or len(seen) != 1
        or not 0 < alpha < 1
        or not 1 <= (rounds := seen.pop()) <= size
    ):
        raise ValueError("invalid_request")
    if any(not 0 <= x <= 1 for c in names for x in table[c]):
        raise ValueError("scores_between_0_and_1")
    races = {(a, b): Wealth(size, 0.0) for a in names for b in names if a != b}
    alive, out, runs = list(names), {}, 0
    for t in range(rounds):
        if len(alive) == 1:
            break
        runs += len(alive)
        for (a, b), w in races.items():
            if a in alive and b in alive:
                w.see(table[a][t] - table[b][t])
        lost = {
            b
            for (a, b), w in races.items()
            if a in alive and b in alive and w.value() >= (len(names) - 1) / alpha
        }
        out |= {b: t + 1 for b in lost}
        alive = [c for c in alive if c not in lost]
    return {"in_the_race": alive, "removed_after": out, "runs": runs, "stop": len(alive) == 1}


def run(payload):
    if payload.get("configurations"):
        out = select(payload["configurations"], payload["size"], payload["alpha"])
    else:
        out = compare(
            payload["new"],
            payload["size"],
            payload["alpha"],
            payload.get("bar"),
            payload.get("old"),
            payload.get("margin", 0),
            payload.get("history"),
        )
    return out | {
        "assumptions": [
            "tasks_drawn_uniformly_without_replacement_from_the_suite",
            "the_order_was_fixed_before_any_result",
            "the_verdict_is_about_this_suite_run_once_not_about_future_tasks",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
