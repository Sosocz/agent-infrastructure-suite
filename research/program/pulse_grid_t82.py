"""Compare cached one-sided mixture inversion with the delivered Pulse engine."""

import json
from math import exp, log, log1p
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter

from backend.engines import pulse_trial as e


def legacy_bound(s, n, threshold, upper):
    """Frozen T81 full-grid scan, retained after the production optimization."""
    if (upper and s == n) or (not upper and s == 0):
        return float(upper)
    a, b = (s / n, 1.0) if upper else (0.0, s / n)
    for _ in range(e.ITERATIONS):
        mid = (a + b) / 2
        if mid == a or mid == b:
            break
        base = s * log(mid) + (n - s) * log1p(-mid)
        terms = [
            s * lq + (n - s) * lr
            for q, (lq, lr) in zip(e.ANYTIME_GRID, e._GRID_LOGS, strict=True)
            if (q < mid if upper else q > mid)
        ]
        if terms:
            top = max(terms)
            statistic = top + log(sum(exp(t - top) for t in terms)) - log(e.ANYTIME_POINTS) - base
        else:
            statistic = float("-inf")
        if upper:
            a, b = (a, mid) if statistic >= threshold else (mid, b)
        else:
            a, b = (mid, b) if statistic >= threshold else (a, mid)
    return b if upper else a


def legacy_interval(sure, possible, n, alpha):
    return invert(legacy_bound, sure, possible, n, alpha)


def invert(bound, sure, possible, n, alpha):
    if not (0 <= sure <= possible <= n) or not 0 < alpha < 1:
        raise ValueError("invalid_binomial")
    if n == 0:
        return 0, e.PPM
    threshold = log(2 / alpha)
    lo = bound(sure, n, threshold, False)
    hi = bound(possible, n, threshold, True)
    return int(lo * e.PPM), min(e.PPM, -int(-hi * e.PPM // 1))


def optimized_interval(sure, possible, n, alpha):
    return invert(e._grid_bound, sure, possible, n, alpha)


def main():
    rng = Random(7839)
    cases = []
    for n in (1, 10, 100, 1000, 10000):
        for alpha in (0.05, 0.001, 1e-6 / 2048):
            cases += [(s, s, n, alpha) for s in sorted({0, 1, n // 2, n - 1, n})]
            for _ in range(10):
                sure = rng.randrange(n + 1)
                possible = rng.randrange(sure, n + 1)
                cases.append((sure, possible, n, alpha))

    def run(fn):
        start = perf_counter()
        result = [fn(*case) for case in cases]
        return result, perf_counter() - start

    expected, _ = run(legacy_interval)
    actual, _ = run(optimized_interval)
    assert actual == expected
    certified, _ = run(e.anytime_interval)
    assert all(cl <= lo <= hi <= ch for (cl, ch), (lo, hi) in zip(certified, expected, strict=True))
    timings = {"old": [], "cached": [], "certified": []}
    for i in range(7):
        order = [
            ("old", legacy_interval),
            ("cached", optimized_interval),
            ("certified", e.anytime_interval),
        ]
        if i % 2:
            order.reverse()
        for label, fn in order:
            result, elapsed = run(fn)
            assert result == (certified if label == "certified" else expected)
            timings[label].append(elapsed)
    extra = []
    for _ in range(1024):
        n = rng.randint(1, 10000)
        s = rng.randrange(n + 1)
        extra.append((s, rng.randrange(s, n + 1), n, 10 ** rng.uniform(-9.3, -0.5)))
    extra += [(s, s, 1_000_000, 0.05) for s in (0, 1, 999999, 1000000)]
    equal = 0
    for case in extra:
        lo, hi = legacy_interval(*case)
        cl, ch = e.anytime_interval(*case)
        assert cl <= lo <= hi <= ch, (case, lo, hi, cl, ch)
        equal += (lo, hi) == (cl, ch)
    result = {
        "cases": len(cases),
        "seed": 7839,
        "equal_ppm_intervals": len(cases),
        "certified_equal_ppm_intervals": sum(
            a == b for a, b in zip(certified, expected, strict=True)
        ),
        "untimed_comparison_cases": len(extra),
        "untimed_equal_ppm_intervals": equal,
        "grid_points": e.ANYTIME_POINTS,
        "warmup_pairs": 1,
        "timed_pairs": 7,
        "seconds": timings,
        "median_speedup": median(timings["old"]) / median(timings["cached"]),
        "certified_median_speedup": median(timings["old"]) / median(timings["certified"]),
        "scope": "pure Python confidence interval inversion, same fixed grid and ppm rounding",
    }
    target = Path(__file__).with_name("results") / "t82-pulse-grid.json"
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
