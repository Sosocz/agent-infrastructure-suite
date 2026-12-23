"""Can the corrections of a fleet create more work than they repair?

regimes[r][i][j] is the mean number of new tasks of kind i that one task of kind j triggers under regime r (normal,
outage, new prompt...). The regime may change at every step. Looking at each regime alone is not enough: two regimes
that both die out can explode when they alternate.

Total work over the horizon, worst order of regimes: backward recursion on the value of one task of each kind,
v -> 1 + B(r)' v. Every non-dominated value vector is kept, so the result is exact. If there are too many, they are
merged into their coordinate-wise maximum: still an upper bound, flagged `exact: false`.
"""

import json
import sys

KEEP = 400


def step(matrix, v):
    return tuple(1 + sum(matrix[i][j] * v[i] for i in range(len(v))) for j in range(len(v)))


def prune(items):
    kept = []
    for v, path in sorted(items, key=lambda x: -sum(x[0])):
        if not any(all(a >= b - 1e-12 for a, b in zip(k, v)) for k, _ in kept):
            kept.append((v, path))
    return kept


def worst(regimes, start, horizon):
    """(total work, exact, order of regimes)."""
    front, exact = [(tuple([1.0] * len(start)), ())], True
    for _ in range(horizon):
        front = prune(
            [(step(m, v), (r, *path)) for v, path in front for r, m in enumerate(regimes)]
        )
        if len(front) > KEEP:
            front, exact = [(tuple(map(max, zip(*(v for v, _ in front)))), front[0][1])], False
    total, path = max((sum(a * b for a, b in zip(v, start)), p) for v, p in front)
    return total, exact, list(path)


def throttle(regimes, start, horizon, limit):
    """Largest share of the triggered tasks that may be let through while total / start stays under the limit."""
    scaled = lambda t: [[[x * t for x in row] for row in m] for m in regimes]
    grows = lambda t: worst(scaled(t), start, horizon)[0] / sum(start)
    if grows(1.0) <= limit:
        return 1.0
    low, high = 0.0, 1.0
    for _ in range(30):
        mid = (low + high) / 2
        low, high = (mid, high) if grows(mid) <= limit else (low, mid)
    return low


def run(p):
    regimes, start, horizon = p["regimes"], p["start"], p["horizon"]
    k = len(start)
    flat = [x for m in regimes for row in m for x in row]
    if not (regimes and 0 < k <= 8 and 0 < horizon <= 60 and sum(start) > 0 and min(start) >= 0):
        raise ValueError("invalid_request")
    if any(len(m) != k or any(len(row) != k for row in m) for m in regimes) or min(flat) < 0:
        raise ValueError("square_non_negative_regimes_required")
    total, exact, path = worst(regimes, start, horizon)
    alone = [worst([m], start, horizon)[0] / sum(start) for m in regimes]
    limit = p.get("limit")
    return {
        "total_work": total,
        "amplification": total / sum(start),
        "each_regime_alone": alone,
        "exact": exact,
        "worst_order": path,
        "let_through": throttle(regimes, start, horizon, limit) if limit else None,
        "assumptions": [
            "means_of_triggered_tasks_are_known_upper_bounds",
            "no_regime_outside_the_list",
            "bound_on_the_mean_not_on_every_run",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
