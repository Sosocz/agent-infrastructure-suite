"""Where a memory that stores its own answers ends up.

An agent answers with the help of its memory and stores its answer. A share `verified` of the answers is corrected
before storage. Let f(q) be the success of the agent when a share q of its memory is right, measured beforehand on a few
values of q. The share of right entries then follows

    q <- G(q) = verified + (1 - verified) f(q).

Its resting points are the solutions of G(q) = q. One is stable when G crosses the diagonal from above. If f is steep
(a vote among recalled entries), there can be two stable points: the same agent, with the same verification, stays
healthy or stays broken depending on where it started. This is the mean-field picture of a majority-vote model.

f is interpolated by straight lines, so the resting points are exact for the interpolated curve. Nothing is promised if
the errors met in use differ from those used to measure f: errors an agent makes itself resemble each other.
"""

import json
import sys
from itertools import pairwise


def line(curve, q):
    for (a, fa), (b, fb) in pairwise(curve):
        if q <= b:
            return fa + (fb - fa) * (q - a) / (b - a)
    return curve[-1][1]


def resting(curve, verified):
    """[(q, stable)] in increasing order. Exact on each segment."""
    g = [
        (q, verified + (1 - verified) * f - q) for q, f in curve
    ]  # G(q) - q, linear between the points
    out = []
    for i, ((a, ga), (b, gb)) in enumerate(pairwise(g)):
        if ga == 0 and (not out or out[-1][0] != a):
            before = g[i - 1][1] if i else 1.0
            out.append((a, before > 0 > gb or (i == 0 and gb < 0)))
        elif ga * gb < 0:
            out.append((a + (b - a) * ga / (ga - gb), ga > 0))
    if g[-1][1] == 0:
        out.append((g[-1][0], g[-2][1] > 0))
    return out


def settle_at(curve, verified, start):
    """The resting point reached from `start` by small steps: the flow follows the sign of G(q) - q."""
    points = [q for q, _ in resting(curve, verified)]
    push = verified + (1 - verified) * line(curve, start) - start
    if push == 0:
        return start
    ahead = [q for q in points if (q > start) == (push > 0) and q != start]
    return (
        (min(ahead) if push > 0 else max(ahead))
        if ahead
        else (curve[-1][0] if push > 0 else curve[0][0])
    )


def least(curve, start, target):
    """Smallest verified share, to a thousandth, that brings a memory from `start` to `target`. None if impossible.

    More verification raises G everywhere, so the state reached never decreases with it: halving is exact.
    """
    if settle_at(curve, 1.0, start) < target:
        return None
    low, high = -1, 1000
    while high - low > 1:
        mid = (low + high) // 2
        low, high = (low, mid) if settle_at(curve, mid / 1000, start) >= target else (mid, high)
    return high / 1000


def run(payload):
    curve = sorted((float(q), float(f)) for q, f in payload["curve"])
    verified, start, target = (float(payload[k]) for k in ("verified", "start", "target"))
    if (
        len(curve) < 2
        or curve[0][0] != 0
        or curve[-1][0] != 1
        or len({q for q, _ in curve}) < len(curve)
    ):
        raise ValueError("curve must go from q = 0 to q = 1, each q once")
    if any(not 0 <= x <= 1 for p in curve for x in p) or any(
        not 0 <= x <= 1 for x in (verified, start, target)
    ):
        raise ValueError("shares between 0 and 1")
    points = resting(curve, verified)
    end = settle_at(curve, verified, start)
    return {
        "resting_points": [{"right_share": round(q, 4), "stable": s} for q, s in points],
        "two_stable_states": sum(s for _, s in points) > 1,
        "memory_ends_at": round(end, 4),
        "success_ends_at": round(line(curve, end), 4),
        "least_verification_to_keep_a_healthy_memory": least(curve, 1.0, target),
        "least_verification_to_repair_this_memory": least(curve, start, target),
        "map": [{"right_share": i / 40, "next": round(verified + (1 - verified) * line(curve, i / 40), 4)} for i in range(41)],
        "assumptions": [
            "errors in use resemble the errors used to measure the curve",
            "answers to verify are drawn at random",
            "old entries leave the memory as new ones come in",
        ],
    }  # fmt: skip


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
