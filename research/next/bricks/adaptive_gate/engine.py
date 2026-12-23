"""Promotion gate for an unbounded, adaptive stream of candidates tested on one private task set.

Candidate i is compared with the current incumbent on the same tasks (exact one-sided sign test on the tasks where
they differ). The optimiser learns one bit: promoted or not. Before test i with at most B promotions there are
T_i = sum_{j < B} C(i-1, j) possible histories. Test i runs at alpha / (i (i+1) T_i).

Guarantee: P(some promoted candidate is not better than the incumbent it replaced) <= alpha, for any optimiser that
sees only the bits. Proof: given the optimiser's own randomness, each history names one fixed pair (candidate,
incumbent), chosen without the task set. Its test is wrong with probability at most its level. Sum over histories,
then over i, using sum 1/(i(i+1)) = 1. The tasks must be independent draws and must never leak to the optimiser.
"""

import json
import sys
from math import comb


def level(index, max_promotions, alpha):
    histories = sum(comb(index - 1, j) for j in range(max_promotions))
    return alpha / (index * (index + 1) * histories)


def sign_p(wins, losses):
    n = wins + losses
    return sum(comb(n, k) for k in range(wins, n + 1)) / 2**n


class Gate:
    def __init__(self, incumbent, max_promotions=3, alpha=0.05):
        if not 0 < alpha < 1 or max_promotions < 1:
            raise ValueError("invalid_gate")
        self.incumbent, self.left = list(incumbent), max_promotions
        self.max, self.alpha, self.tests = max_promotions, alpha, 0

    def submit(self, candidate):
        if len(candidate) != len(self.incumbent):
            raise ValueError("paired_outcomes_required")
        if not self.left:
            return False
        self.tests += 1
        wins = sum(c > i for c, i in zip(candidate, self.incumbent))
        losses = sum(c < i for c, i in zip(candidate, self.incumbent))
        if sign_p(wins, losses) > level(self.tests, self.max, self.alpha):
            return False
        self.incumbent, self.left = list(candidate), self.left - 1
        return True


def run(payload):
    gate = Gate(payload["incumbent"], payload["max_promotions"], payload["alpha"])
    return {
        "promoted": [gate.submit(c) for c in payload["candidates"]],
        "assumptions": [
            "tasks_are_independent_draws",
            "optimiser_sees_only_promotion_bits",
            "outcomes_paired_by_task",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
