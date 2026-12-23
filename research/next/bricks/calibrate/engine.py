"""Certified success rate of a finite batch, from a cheap judge on every item and exact labels on a few.

The batch has M items, all judged. Inside each judge verdict (stratum) a uniformly random sample without
replacement, drawn after the verdicts are frozen, receives an exact label. Two exact intervals are offered. Both cover
the true rate of this batch with probability at least 1 - alpha, whatever the judge's errors are. The method must be
chosen before the labels are seen.

  joint  (default, two strata) Each stratum gives a one-sided exact p-value, the statistic is their product, and its exact
         distribution is computed under every pair of true counts (a, b). A pair is kept when its p-value exceeds
         alpha / 2. The bounds are the smallest and the largest a + b kept: the p-value is maximised over the unknown
         split. Principle: Wendell and Schmee (1996), Stark's combination of strata.
  split  each stratum is bounded alone at alpha / (2 * strata), then the bounds are added. Any number of strata, wider.

Nothing is claimed about future items.
"""

import json
import sys
from functools import cache
from math import comb, log

SLACK = 1e-9  # a pair is dropped only when its probability is below the level by more than rounding error


@cache
def bounds(size, drawn, hits, risk):
    """Exact one-sided bounds, each at `risk`, on the successes among `size` items."""
    if not 0 <= hits <= drawn <= size:
        raise ValueError("invalid_sample")
    total = comb(size, drawn)

    def tail(k, xs):
        return sum(comb(k, x) * comb(size - k, drawn - x) for x in xs) / total

    lo, hi = hits, size - drawn + hits
    a, b = lo, hi  # smallest k for which observing at least `hits` is not too surprising
    while a < b:
        mid = (a + b) // 2
        if tail(mid, range(hits, drawn + 1)) > risk:
            b = mid
        else:
            a = mid + 1
    c, d = lo, hi  # largest k for which observing at most `hits` is not too surprising
    while c < d:
        mid = (c + d + 1) // 2
        if tail(mid, range(hits + 1)) > risk:
            c = mid
        else:
            d = mid - 1
    return a, c


@cache
def _row(size, drawn, k):
    """pmf[x] and upper[x] = P(at least x successes in the sample), when the stratum holds k successes."""
    total = comb(size, drawn)
    counts = [comb(k, x) * comb(size - k, drawn - x) for x in range(drawn + 1)]
    acc, upper = 0, [0.0] * (drawn + 2)
    for x in range(drawn, -1, -1):
        acc += counts[x]
        upper[x] = acc / total
    return [c / total for c in counts], upper


def _fused_p(first, second, a, b, level):
    """Exact P(p1 * p2 <= observed product) under (a, b), p_i being the one-sided p-value of stratum i."""
    (n1, m1, h1), (n2, m2, h2) = first, second
    pmf, up1 = _row(n1, m1, a)
    _, up2 = _row(n2, m2, b)
    seen = up1[h1] * up2[h2]
    if (
        seen <= 0 or seen * (1 - log(seen)) <= level
    ):  # valid upper bound of the p-value (Fisher), avoids the sum
        return 0.0
    seen *= 1 + SLACK
    x2, p = m2 + 1, 0.0
    for x1 in range(m1 + 1):  # up1 falls with x1, so the smallest sufficient x2 can only fall
        while x2 and up1[x1] * up2[x2 - 1] <= seen:
            x2 -= 1
        p += pmf[x1] * up2[x2]
    return p


def _lowest(first, second, level):
    """Smallest a + b not rejected. Sums are visited in increasing order, so no monotonicity is assumed."""
    (n1, m1, h1), (n2, m2, h2) = first, second
    a_max, b_max = n1 - m1 + h1, n2 - m2 + h2
    for total in range(h1 + h2, a_max + b_max + 1):
        for a in range(max(h1, total - b_max), min(a_max, total - h2) + 1):
            if _fused_p(first, second, a, total - a, level) > level:
                return total
    raise AssertionError("the largest pair is never rejected")


@cache
def _joint(strata, alpha):
    level = alpha / 2 * (1 - SLACK)
    low = _lowest(*strata, level)
    flipped = [
        (n, m, m - h) for n, m, h in strata
    ]  # the upper bound is the lower bound on failures
    return low, sum(n for n, _, _ in strata) - _lowest(*flipped, level)


def allocate(sizes, budget):
    """Proportional allocation with at least one label per non-empty stratum."""
    total = sum(sizes)
    if budget < sum(s > 0 for s in sizes) or budget > total:
        raise ValueError("invalid_budget")
    out = [min(s, max(1, budget * s // total)) if s else 0 for s in sizes]
    while sum(out) != budget:
        step = 1 if sum(out) < budget else -1
        i = max(
            (i for i, s in enumerate(sizes) if (out[i] < s if step > 0 else out[i] > 1)),
            key=lambda i: step * (budget * sizes[i] / total - out[i]),
        )
        out[i] += step
    return out


def certify(strata, alpha, method="joint"):
    """strata: [{"size", "labelled", "successes"}]."""
    live = [(s["size"], s["labelled"], s["successes"]) for s in strata if s["size"]]
    if not 0 < alpha < 1 or not live or method not in ("joint", "split"):
        raise ValueError("invalid_request")
    if any(not 0 <= h <= m <= n or not m for n, m, h in live):
        raise ValueError("invalid_sample")
    total = sum(s[0] for s in live)
    if len(live) == 1 or method == "split":
        pairs = [bounds(*s, alpha / (2 * len(live))) for s in live]
        return sum(p[0] for p in pairs) / total, sum(p[1] for p in pairs) / total
    if len(live) > 2 or total > 5000:
        raise ValueError("joint_needs_at_most_two_strata_and_5000_items")
    low, high = _joint(tuple(live), alpha)
    return low / total, high / total


def run(payload):
    low, high = certify(payload["strata"], payload["alpha"], payload.get("method", "joint"))
    return {
        "lower": low,
        "upper": high,
        "assumptions": [
            "labels_are_exact",
            "labelled_items_drawn_uniformly_after_verdicts_are_frozen",
            "method_and_label_budget_fixed_before_labels",
            "statement_about_this_batch_only",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
