"""Reliability over k repetitions from m < k trials per task.

Each task has its own unknown success rate p. "Succeeds k times in a row" has probability E[p^k] over tasks, which is
not (E[p])^k. With m trials per task the data only inform the first m moments of p. Every law of p compatible with
them is admitted, and the smallest and largest E[p^k] are computed. No shape is assumed for the law. The same method
bounds the share of tasks that a majority vote of n answers would get right, which tells whether more votes can help.

Confidence. The number of tasks with j successes out of m gives, for each j, an exact two-sided interval on the
probability of j successes (Clopper and Pearson), at level alpha / (m + 1) each. The bounds are taken over all laws
inside these intervals, so P(E[p^k] outside [lower, upper]) <= alpha.

Computation. A linear program over laws on a grid of rates proposes multipliers. By weak duality any multipliers
c_j = down_j - up_j with up, down >= 0 give a valid bound once  sum_j c_j b_j(p) + shift <= target(p)  holds for every
p in [0, 1], where b_j are the binomial weights. The left side is a polynomial in Bernstein form, so its second
derivative is bounded and the worst violation is enclosed by subdivision, then subtracted. A bad solution of the linear
program would loosen the bound, never break it.
"""

import json
import sys
from functools import cache
from heapq import heapify, heappop, heappush
from math import comb

GRID, TOLERANCE = 201, 1e-6


def _simplex(cost, rows, right):
    """min cost.x with rows.x = right, x >= 0, right >= 0. Two phases, dense tableau. Returns the row multipliers."""
    m, n = len(rows), len(cost)
    table = [
        [*map(float, r), *(float(i == j) for j in range(m)), float(b)]
        for i, (r, b) in enumerate(zip(rows, right))
    ]
    basis = list(range(n, n + m))

    def pivot(i, j):
        head = table[i] = [x / table[i][j] for x in table[i]]
        for r, row in enumerate(table):
            if r != i and row[j]:
                table[r] = [x - row[j] * y for x, y in zip(row, head)]
        basis[i] = j
        return head

    for phase in (1, 2):
        c = [0.0] * n + [1.0] * m if phase == 1 else [*cost, *[0.0] * m]
        line = [
            x - sum(c[b] * row[j] for b, row in zip(basis, table)) for j, x in enumerate([*c, 0.0])
        ]
        for step in range(5000):
            free = [j for j in range(n) if line[j] < -1e-10]
            if not free:
                break
            j = (
                free[0] if step > 200 else min(free, key=line.__getitem__)
            )  # Bland's rule ends any cycle
            ratios = [
                (row[-1] / row[j], basis[i], i) for i, row in enumerate(table) if row[j] > 1e-9
            ]
            if not ratios:
                raise ValueError("unbounded")
            head = pivot(min(ratios)[2], j)
            line = [x - line[j] * y for x, y in zip(line, head)]
        if phase == 1:
            if -line[-1] > 1e-7:
                raise ValueError("no_law_fits_the_intervals")
            for i in range(
                m
            ):  # artificial variables still in the basis are zero: replace them, or drop a redundant row
                if basis[i] >= n:
                    j = max(range(n), key=lambda j: abs(table[i][j]))
                    if abs(table[i][j]) > 1e-7:
                        pivot(i, j)
                    else:
                        table[i][:n] = [0.0] * n
    return [-x for x in line[n : n + m]]


def _enclosed_minimum(value, curvature):
    """Lower bound, within TOLERANCE, of the minimum on [0, 1]. curvature(a, b) bounds |second derivative| on [a, b]."""

    def cell(a, b, fa, fb):
        return min(fa, fb) - curvature(a, b) * (b - a) ** 2 / 8, a, b, fa, fb

    points = [i / 64 for i in range(65)]
    known = [value(p) for p in points]
    cells = [cell(*x) for x in zip(points, points[1:], known, known[1:])]
    heapify(cells)
    best = min(known)
    for _ in range(100_000):
        if best - cells[0][0] <= TOLERANCE:
            break
        _, a, b, fa, fb = heappop(cells)
        mid = (a + b) / 2
        fm = value(mid)
        best = min(best, fm)
        heappush(cells, cell(a, mid, fa, fm))
        heappush(cells, cell(mid, b, fm, fb))
    return cells[0][0]


def _streak(k):
    """p^k and a bound of its second derivative on [a, b]."""
    return lambda p: p**k, lambda a, b: k * (k - 1) * b ** max(k - 2, 0)


def _majority(n):
    """P(more than half of n independent votes are right), n odd, and a bound of its second derivative on [a, b]."""
    h = (n + 1) // 2
    slope = h * comb(n, h)  # first derivative: slope * (p (1 - p))^(h - 1)

    def value(p):
        return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(h, n + 1))

    def bend(a, b):
        if h == 1:
            return 0.0
        top = 0.25 if a <= 0.5 <= b else max(a * (1 - a), b * (1 - b))
        return slope * (h - 1) * top ** (h - 2) * max(abs(1 - 2 * a), abs(1 - 2 * b))

    return value, bend


def _lowest(low, high, goal, sign):
    """Lower bound of E[sign * target(p)] when P(j successes) lies in [low_j, high_j]."""
    target, target_bend = goal
    m = len(low) - 1
    grid = [i / (GRID - 1) for i in range(GRID)]
    weights = [[comb(m, j) * p**j * (1 - p) ** (m - j) for p in grid] for j in range(m + 1)]
    # A law off the grid is matched by grid laws up to this error. Only the proposal uses it, not the bound.
    slip = m * m / (2 * (GRID - 1) ** 2)
    size, rows, right = 2 * (m + 1), [], []
    for j, w in enumerate(weights):  # w.x + slack = high, w.x - slack = low
        for bound, slack in ((high[j] + slip, 1.0), (max(0.0, low[j] - slip), -1.0)):
            rows.append([*w, *(slack if len(rows) == i else 0.0 for i in range(size))])
            right.append(bound)
    rows.append([1.0] * GRID + [0.0] * size)
    right.append(1.0)
    y = _simplex([sign * target(p) for p in grid] + [0.0] * size, rows, right)
    up = [max(0.0, -y[2 * j]) for j in range(m + 1)]
    down = [max(0.0, y[2 * j + 1]) for j in range(m + 1)]
    c = [d - u for d, u in zip(down, up)]
    bend = (
        m * (m - 1) * max((abs(c[j + 2] - 2 * c[j + 1] + c[j]) for j in range(m - 1)), default=0.0)
    )

    def gap(p):
        return sign * target(p) - sum(
            c[j] * comb(m, j) * p**j * (1 - p) ** (m - j) for j in range(m + 1)
        )

    shift = _enclosed_minimum(gap, lambda a, b: target_bend(a, b) + bend)
    return shift + sum(d * x for d, x in zip(down, low)) - sum(u * x for u, x in zip(up, high))


@cache
def _exact_interval(x, n, risk):
    """Clopper and Pearson, each side at `risk`, found by bisection and rounded outwards."""

    def at_most(k, p):
        return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1))

    def cut(wide, narrow, too_far):
        for _ in range(50):
            mid = (wide + narrow) / 2
            wide, narrow = (mid, narrow) if too_far(mid) else (wide, mid)
        return wide

    low = cut(0.0, x / n, lambda p: 1 - at_most(x - 1, p) <= risk) if x else 0.0
    high = cut(1.0, x / n, lambda p: at_most(x, p) <= risk) if x < n else 1.0
    return low, high


def horizon(counts, k, alpha, votes=None):
    """counts[j]: number of tasks with j successes out of m = len(counts) - 1 trials.

    Bounds the share of tasks that succeed k times in a row, or, with `votes`, the share where a strict majority of
    that many answers is right.
    """
    if votes is not None and not (1 <= votes <= 99 and votes % 2):
        raise ValueError("invalid_request")
    m, n = len(counts) - 1, sum(counts)
    if not 1 <= m <= 8 or n < 1 or min(counts) < 0 or not 1 <= k <= 1000 or not 0 <= alpha < 1:
        raise ValueError("invalid_request")
    if alpha:
        low, high = zip(*(_exact_interval(x, n, alpha / (2 * (m + 1))) for x in counts))
    else:  # the moments are taken as exact: shows what m trials can never tell
        low = high = [x / n for x in counts]
    goal = _majority(votes) if votes else _streak(k)
    lower, upper = _lowest(low, high, goal, 1), -_lowest(low, high, goal, -1)
    mean = sum(j * x for j, x in enumerate(counts)) / (n * m)
    return {
        "lower": max(0.0, lower),
        "upper": min(1.0, upper),
        "independent_guess": goal[0](mean),
    }


def run(payload):
    return horizon(
        payload["counts"], payload.get("k", 1), payload["alpha"], payload.get("votes")
    ) | {
        "assumptions": [
            "tasks_are_independent_draws",
            "trials_of_one_task_are_independent_with_a_fixed_rate",
            "alpha_zero_means_moments_known_exactly",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
