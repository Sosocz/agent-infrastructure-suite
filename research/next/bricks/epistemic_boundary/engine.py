"""What can be claimed when outcomes are missing or a kind of task was never tried.

Per stratum the real number of successes lies between "every missing outcome is a failure" and "every missing outcome is
a success". Exact binomial bounds are taken at those two ends, so they hold for any missingness, including outcomes
hidden because they failed. A stratum never tried keeps the whole interval [0, 1]. Strata share alpha (union bound).
The width is split into its three causes, which tells what to buy next: more trials, missing outcomes, or new tasks.
"""

import json
import sys
from math import comb


def tail(k, n, p):
    return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1))


def upper(k, n, alpha):
    if k >= n:
        return 1.0
    low, high = k / n, 1.0
    for _ in range(50):
        mid = (low + high) / 2
        low, high = (mid, high) if tail(k, n, mid) > alpha else (low, mid)
    return high


def interval(strata, alpha):
    if not strata or not 0 < alpha < 1 or abs(sum(s["weight"] for s in strata) - 1) > 1e-6:
        raise ValueError("weights_must_sum_to_one")
    tried = [s for s in strata if s["successes"] + s["failures"] + s["missing"]]
    each = alpha / (2 * len(tried)) if tried else 0
    low = high = sampling = missing = uncovered = 0.0
    for s in strata:
        k, u = s["successes"], s["missing"]
        n = k + s["failures"] + u
        if min(k, u, s["failures"], s["weight"]) < 0:
            raise ValueError("negative_count")
        if not n:
            high += s["weight"]
            uncovered += s["weight"]
            continue
        a, b = 1 - upper(n - k, n, each), upper(k + u, n, each)
        low += s["weight"] * a
        high += s["weight"] * b
        missing += s["weight"] * u / n
        sampling += s["weight"] * (b - a - u / n)
    return {
        "low": low,
        "high": min(high, 1.0),
        "width_from": {"sampling": sampling, "missing_outcomes": missing, "never_tried": uncovered},
    }


def run(p):
    alpha = p.get("alpha", 0.05)
    other = p.get("other")
    first = interval(p["strata"], alpha / 2 if other else alpha)
    out = first | {
        "buy_next": max(first["width_from"], key=first["width_from"].get),
        "comparison": None,
    }
    if other:
        second = interval(other, alpha / 2)
        gap = [first["low"] - second["high"], first["high"] - second["low"]]
        verdict = (
            "first_is_better" if gap[0] > 0 else "second_is_better" if gap[1] < 0 else "cannot_tell"
        )
        out["comparison"] = {"other": second, "difference": gap, "verdict": verdict}
    return out | {
        "assumptions": [
            "tasks_inside_a_stratum_are_independent_draws",
            "weights_describe_the_future_mix",
            "every_attempt_is_registered_even_without_an_outcome",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
