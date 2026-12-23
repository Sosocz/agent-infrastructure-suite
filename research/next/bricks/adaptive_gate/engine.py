"""Promotion gate for an unbounded, adaptive stream of candidates tested on one private task set.

Candidate i is compared with the current incumbent on the same tasks: exact one-sided sign test on the tasks where the
two binary outcomes differ. The optimiser learns one bit: promoted or not. After promotions reached at gaps
g_1..g_j, the g-th test since the last promotion runs at

    alpha * w(g_1) ... w(g_j) * w(g),    sum of w over 1, 2, 3, ... <= 1.

Guarantee: P(some promoted candidate is not better than the incumbent it replaced) <= alpha, for any optimiser that
sees only the bits, any number of candidates and any number of promotions.

Proof. Fix the optimiser's own randomness. Histories form a tree and each node names one pair (candidate, incumbent),
chosen without the task set. Call a node bad when its candidate is not better. The first false promotion happens at a
bad node with no bad promoted ancestor. Let S(v) be the sum of the levels of the topmost bad nodes in the family of v,
where the family of v is v and all nodes reached after promoting v. If v is bad, S(v) = level(v). Otherwise S(v) is a
sum over the nodes that follow its promotion, whose levels add up to at most level(v). By induction on the depth
S(v) <= level(v), and the first chain adds up to at most alpha. A union bound over topmost bad nodes ends the proof.
A deserved promotion therefore hands its level on, as in fixed-sequence and graphical testing (Maurer 1995, Bretz et
al. 2009). Only the wait before it is paid for.

Outcomes are 0 or 1. With graded scores a sign test says nothing about the mean. Units must be independent draws: when
tasks come in families, declare `units` and one task per family, the first one listed, is used.

`allocation` (optional). "gap" is the rule above. "rounds" is the one of REUSE (Sun et al. 2026) for one candidate per
round: at round t after p promotions, alpha w(t) w(p + 1) / binomial(t - 1, p), whose sum over all histories is at most
alpha. "both" runs each test at the mean of the two levels. The union bound over topmost bad nodes is linear in the
levels, so the mean keeps the guarantee, and never loses more than a factor two against the better of the two.

`horizon` (optional) promises at most that many candidates between two promotions: w = 1 / horizon.
"""

import json
import sys
from math import comb


def weight(gap, horizon=None):
    if horizon:
        return 1 / horizon if gap <= horizon else 0.0
    return 1 / (gap * (gap + 1))


def sign_p(wins, losses):
    n = wins + losses
    return sum(comb(n, k) for k in range(wins, n + 1)) / 2**n


class Gate:
    def __init__(self, incumbent, alpha=0.05, horizon=None, units=None, allocation="gap"):
        if (
            not 0 < alpha < 1
            or (horizon is not None and horizon < 1)
            or allocation not in ("gap", "rounds", "both")
        ):
            raise ValueError("invalid_gate")
        self.size = len(incumbent)
        units = range(self.size) if units is None else units
        if len(units) != self.size:
            raise ValueError("one_unit_per_task")
        first = {}
        for i, unit in enumerate(units):
            first.setdefault(unit, i)
        self.kept = sorted(first.values())
        self.incumbent, self.horizon = self._bits(incumbent), horizon
        self.share, self.gap, self.promotions = alpha, 0, 0
        self.alpha, self.round, self.allocation = alpha, 0, allocation

    def _bits(self, outcomes):
        if len(outcomes) != self.size:
            raise ValueError("paired_outcomes_required")
        if any(x not in (0, 1) for x in outcomes):
            raise ValueError("binary_outcomes_required")
        return [int(outcomes[i]) for i in self.kept]

    def level(self):
        """Level of the next test."""
        gap = self.share * weight(self.gap + 1, self.horizon)
        t, p = self.round + 1, self.promotions
        rounds = self.alpha * weight(t) * weight(p + 1) / comb(t - 1, p)
        return {"gap": gap, "rounds": rounds, "both": (gap + rounds) / 2}[self.allocation]

    def submit(self, candidate):
        candidate, level = self._bits(candidate), self.level()
        handed = self.share * weight(self.gap + 1, self.horizon)
        self.gap += 1
        self.round += 1
        wins = sum(c > i for c, i in zip(candidate, self.incumbent))
        losses = sum(c < i for c, i in zip(candidate, self.incumbent))
        if sign_p(wins, losses) > level:
            return False
        self.incumbent = candidate
        self.share, self.gap, self.promotions = handed, 0, self.promotions + 1
        return True


def run(payload):
    gate = Gate(
        payload["incumbent"],
        payload["alpha"],
        payload.get("horizon"),
        payload.get("units"),
        payload.get("allocation", "gap"),
    )
    return {
        "promoted": [gate.submit(c) for c in payload["candidates"]],
        "next_level": gate.level(),
        "independent_units": len(gate.kept),
        "assumptions": [
            "units_are_independent_draws",
            "optimiser_sees_only_promotion_bits",
            "outcomes_binary_and_paired_by_task",
            "tasks_listed_and_units_declared_before_outcomes",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
