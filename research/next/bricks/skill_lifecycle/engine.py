"""Promote a lesson only on proof that it helps, retire it when it starts to hurt.

Each trial task is played twice, with and without the lesson. Only pairs that disagree carry information.

Promotion: betting on the disagreements, mixed uniformly over every win rate in [1/2, 1]. If the lesson does not help,
the wealth is a non-negative supermartingale, so it ever reaches 1 / alpha with probability at most alpha (Ville 1939).
It may be checked after every task. The k-th trial of the same lesson uses alpha / 2^k: at most alpha over its life.

Retirement: a Shiryaev-Roberts e-detector on audited pairs. While the lesson is not harmful, the expected number of
audited disagreements before a false retirement is at least `patience` (Shin, Ramdas, Rinaldo 2022). How often to audit
may depend on the past: `audit_all` asks to check every task while the alarm is high, without weakening the bound.

A trial without proof after `give_up` disagreements is abandoned: stopping early never raises the error above alpha.
"""

import json
import sys
from functools import cache
from math import comb, exp, lgamma, log

STAKES = (0.2, 0.4, 0.6, 0.8)


@cache
def wealth(wins, losses):
    """2^n * 2 * integral over p in [1/2, 1] of p^wins (1-p)^losses."""
    n = wins + losses
    share = sum(comb(n + 1, k) for k in range(wins + 1)) / 2 ** (n + 1)
    return 2 * exp(n * log(2) + lgamma(wins + 1) + lgamma(losses + 1) - lgamma(n + 2)) * share


class Lesson:
    def __init__(self, alpha=0.05, patience=200, give_up=150):
        if not 0 < alpha < 1 or patience <= 1 or give_up < 1:
            raise ValueError("invalid_request")
        self.alpha, self.patience, self.give_up = alpha, patience, give_up
        self.state, self.trial = "trial", 1
        self._reset()

    def _reset(self):
        self.wins = self.losses = 0
        self.alarm = [0.0] * len(STAKES)

    def evidence(self):
        if self.state == "promoted":
            return sum(self.alarm) / len(STAKES) / self.patience
        return wealth(self.wins, self.losses) * self.alpha / 2**self.trial

    def audit_all(self, level=0.05):
        return self.state == "trial" or self.evidence() >= level

    def observe(self, with_lesson, without):
        """One pair. Returns the event it causes, if any. Evidence 1 means the threshold is reached."""
        if with_lesson == without or self.state == "abandoned":
            return None
        won = with_lesson > without
        self.wins += won
        self.losses += not won
        if self.state == "promoted":
            self.alarm = [(1 + r) * (1 - s if won else 1 + s) for r, s in zip(self.alarm, STAKES)]
        if self.evidence() < 1:
            if self.state == "trial" and self.wins + self.losses >= self.give_up:
                self.state = "abandoned"
                return "abandoned"
            return None
        event = "retired" if self.state == "promoted" else "promoted"
        self.state = "trial" if event == "retired" else "promoted"
        self.trial += event == "retired"
        self._reset()
        return event


def run(payload):
    lesson = Lesson(
        payload.get("alpha", 0.05), payload.get("patience", 200), payload.get("give_up", 150)
    )
    events, trace = [], []
    for i, (on, off) in enumerate(payload["pairs"]):
        if on not in (0, 1) or off not in (0, 1):
            raise ValueError("binary_outcomes_required")
        event = lesson.observe(on, off)
        if event:
            events.append({"after_pair": i + 1, "event": event})
        trace.append(round(lesson.evidence(), 6))
    return {
        "state": lesson.state,
        "use_the_lesson": lesson.state == "promoted",
        "events": events,
        "evidence": lesson.evidence(),
        "audit_every_task": lesson.audit_all(),
        "trace": trace,
        "assumptions": [
            "both_runs_of_a_pair_start_from_the_same_state",
            "pairs_are_independent_given_the_past",
            "outcomes_are_checked_by_something_other_than_the_agent",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
