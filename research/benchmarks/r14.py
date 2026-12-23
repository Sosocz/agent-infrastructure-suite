"""Fixed 95% Bernoulli mixture experiment, independent of production FailureBank."""

import json
from fractions import Fraction
from math import comb, log, log1p
from pathlib import Path


def interval(k: int, n: int):
    """Floating-point width benchmark only. No deployment decision uses these roots."""
    if not 0 <= k <= n or n == 0:
        raise ValueError("invalid cohort")
    cutoff = -log(20 * (n + 1) * comb(n, k))

    def root(outside, inside):
        for _ in range(60):
            mid = (outside + inside) / 2
            if mid in (outside, inside):
                break
            if k * log(mid) + (n - k) * log1p(-mid) <= cutoff:
                outside = mid
            else:
                inside = mid
        return outside

    return root(0.0, k / n) if k else 0.0, root(1.0, k / n) if k < n else 1.0


def crossing(rate: Fraction, horizon: int) -> Fraction:
    """Exact probability of at least one exclusion of the true rate by the horizon."""
    if not 0 <= rate <= 1 or horizon < 1:
        raise ValueError("invalid experiment")
    a, b = rate.numerator, rate.denominator
    # Paths of length n have common denominator b**n. Keep only surviving numerators.
    live = [1]
    total = 1
    for n in range(1, horizon + 1):
        total *= b
        next_live = [0] * (n + 1)
        for k, mass in enumerate(live):
            next_live[k] += mass * (b - a)
            next_live[k + 1] += mass * a
        for k, mass in enumerate(next_live):
            if mass and total >= 20 * (n + 1) * comb(n, k) * a**k * (b - a) ** (n - k):
                next_live[k] = 0
        live = next_live
    return Fraction(total - sum(live), total)


def main():
    from research.validation.oracles_r2 import howard

    source = Path(__file__).resolve().parents[1] / "validation" / "results_r2.json"
    baseline = json.loads(source.read_text(encoding="utf-8"))["R14"]["widths_lo_hi_width"]
    widths = {}
    for pair, row in baseline.items():
        lo, hi = interval(*map(int, pair.split("/")))
        widths[pair] = {name: values[2] for name, values in row.items()}
        widths[pair]["uniform_mixture"] = round(hi - lo, 5)
    exits = {}
    for rate in (Fraction(1, 100), Fraction(1, 20), Fraction(1, 2)):
        prob = crossing(rate, 256)
        exits[str(rate)] = {"probability": float(prob), "exact": str(prob)}
    # Check a larger balanced cohort before generalizing the comparison.
    n = 1_000_000
    widths["500000/1000000"] = {}
    for label, fn in (("howard_stitched", howard), ("uniform_mixture", interval)):
        lo, hi = fn(n // 2, n)
        widths["500000/1000000"][label] = round(hi - lo, 8)
    print(json.dumps({"widths": widths, "first_exit_by_256": exits}, indent=2))


if __name__ == "__main__":
    main()
