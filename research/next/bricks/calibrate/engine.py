"""Certified success rate of a finite batch, from a cheap judge on every item and exact labels on a few.

The batch has M items, all judged. Inside each judge verdict (stratum) a uniformly random sample without
replacement, drawn after the verdicts are frozen, receives an exact label. The number of successes of a stratum is
bounded by inverting the exact hypergeometric tail at alpha / (2 * strata). Summing the bounds gives an interval
that covers the true rate of this batch with probability at least 1 - alpha, whatever the judge's errors are.
A bad judge makes the interval wide, never wrong. Nothing is claimed about future items.
"""

import json
import sys
from functools import cache
from math import comb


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


def certify(strata, alpha):
    """strata: [{"size", "labelled", "successes"}]."""
    if not 0 < alpha < 1 or not strata:
        raise ValueError("invalid_request")
    live = [s for s in strata if s["size"]]
    total = sum(s["size"] for s in live)
    pairs = [
        bounds(s["size"], s["labelled"], s["successes"], alpha / (2 * len(live))) for s in live
    ]
    return sum(p[0] for p in pairs) / total, sum(p[1] for p in pairs) / total


def run(payload):
    low, high = certify(payload["strata"], payload["alpha"])
    return {
        "lower": low,
        "upper": high,
        "assumptions": [
            "labels_are_exact",
            "labelled_items_drawn_uniformly_after_verdicts_are_frozen",
            "statement_about_this_batch_only",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
