"""Pulse anytime-valid bounds: coverage under continuous monitoring, width, drift detection.

Run: .local/claude-venv/Scripts/python -m research.program.pulse_anytime --output <json>

Three questions, frozen before the run:
H1 (validity): when every unit is examined and a reader may stop at any look, the anytime
    bounds miss the true rate in at most alpha of the sequences; the fixed-sample exact bounds
    (Clopper-Pearson), consulted at every look, miss it far more often.
H2 (price): at a fixed sample size the anytime interval is at most 2.2 times as wide as the
    Clopper-Pearson interval, for n between 10 and 10 000.
H3 (drift): the e-detector raises a false alarm before unit 2 000 in at most alpha of the
    stationary sequences (threshold horizon/alpha), and detects a drop from 0.95 to 0.85 with a
    median delay under 300 units (expected about log(horizon/alpha) / KL = 10.6 / 0.070 = 151,
    plus the price of the mixture). The drop to 0.90 (KL 0.021) is measured, without verdict.

The simulation reproduces the engine's statistic in vectorized form; a test checks it against
the engine on random inputs.
"""

import argparse
import json
from math import lgamma, log

import numpy as np

from backend.engines import pulse_trial as engine

ALPHA = 0.05


def grid():
    k = len(engine.ANYTIME_GRID)
    q = np.array(engine.ANYTIME_GRID)
    return q, np.log(q), np.log1p(-q), k


def log_mixture(s, f, p, upper):
    """Vectorized over sequences: s, f arrays; p scalar. Same statistic as the engine."""
    q, lq, lr, k = grid()
    mask = q < p if upper else q > p
    terms = np.outer(s, lq[mask]) + np.outer(f, lr[mask])
    top = terms.max(axis=1)
    mix = top + np.log(np.exp(terms - top[:, None]).sum(axis=1)) - log(k)
    return mix - (s * log(p) + f * np.log1p(-p))


def binom_logcdf_tables(n, p):
    """lower[t][s] = log P(X <= s), upper[t][s] = log P(X >= s) for X ~ Bin(t, p), t <= n."""
    lo, hi = [], []
    for t in range(n + 1):
        ks = np.arange(t + 1)
        lg = np.array([lgamma(t + 1) - lgamma(k + 1) - lgamma(t - k + 1) for k in ks])
        logpmf = lg + ks * log(p) + (t - ks) * log(1 - p)
        lo.append(np.logaddexp.accumulate(logpmf))
        hi.append(np.logaddexp.accumulate(logpmf[::-1])[::-1])
    return lo, hi


def coverage(p, n, sequences, rng):
    """Fraction of sequences in which some look 1..n excludes p (two-sided, alpha)."""
    x = rng.random((sequences, n)) < p
    s = np.cumsum(x, axis=1)
    threshold = log(2 / ALPHA)
    lo, hi = binom_logcdf_tables(n, p)
    any_cs = np.zeros(sequences, bool)
    any_cp = np.zeros(sequences, bool)
    for t in range(1, n + 1):
        st = s[:, t - 1]
        # At a given look, paths with the same count have identical statistics.
        unique, inverse = np.unique(st, return_inverse=True)
        ft = t - unique
        miss = (log_mixture(unique, ft, p, False) >= threshold) | (
            log_mixture(unique, ft, p, True) >= threshold
        )
        any_cs |= miss[inverse]
        # Clopper-Pearson excludes p exactly when one binomial tail at p is below alpha/2.
        any_cp |= (hi[t][st] < log(ALPHA / 2)) | (lo[t][st] < log(ALPHA / 2))
    return float(any_cs.mean()), float(any_cp.mean())


def widths():
    rows = []
    for n in (10, 30, 100, 300, 1000, 3000, 10000):
        for rate in (0.5, 0.9, 0.99):
            s = round(rate * n)
            a = engine.anytime_interval(s, s, n, ALPHA)
            c = engine.clopper_pearson(s, n, ALPHA)
            rows.append(
                {
                    "n": n,
                    "successes": s,
                    "anytime_ppm": a,
                    "clopper_pearson_ppm": c,
                    "ratio": round((a[1] - a[0]) / max(1, c[1] - c[0]), 3),
                }
            )
    return rows


def drift(sequences, rng, horizon=2000, change=500, before=0.95, after=0.85):
    """False alarms on stationary data and detection delay after a drop."""
    false_alarm = 0
    for _ in range(sequences):
        x = ["success" if v else "failure" for v in rng.random(horizon) < before]
        if engine.drift_alarm(x, before, ALPHA, horizon) is not None:
            false_alarm += 1
    delays = []
    for _ in range(sequences):
        x = (rng.random(change) < before).tolist() + (rng.random(horizon - change) < after).tolist()
        x = ["success" if v else "failure" for v in x]
        at = engine.drift_alarm(x, before, ALPHA, horizon)
        delays.append(None if at is None else at - change)
    # The first changed observation is numbered change+1 (1-based alarm times).
    early = sum(d is not None and d <= 0 for d in delays)
    found = sorted(d for d in delays if d is not None and d > 0)
    return {
        "sequences": sequences,
        "horizon": horizon,
        "false_alarm_rate_stationary": false_alarm / sequences,
        "alarms_before_change": early,
        "detected_after_change": len(found),
        "median_delay": found[len(found) // 2] if found else None,
        "p90_delay": found[int(len(found) * 0.9)] if found else None,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--seed", type=int, default=78)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)
    cov = {}
    for p in (0.5, 0.9, 0.99):
        cs, cp = coverage(p, 1000, 2000, rng)
        cov[str(p)] = {"anytime_miss_rate": cs, "clopper_pearson_peeking_miss_rate": cp}
    w = widths()
    d = drift(300, rng)
    d90 = drift(100, rng, after=0.90)
    verdicts = {
        "H1": all(v["anytime_miss_rate"] <= ALPHA for v in cov.values())
        and all(v["clopper_pearson_peeking_miss_rate"] > ALPHA for v in cov.values()),
        "H2": all(r["ratio"] <= 2.2 for r in w),
        "H3": d["false_alarm_rate_stationary"] <= ALPHA
        and d["median_delay"] is not None
        and d["median_delay"] < 300,
    }
    result = {
        "alpha": ALPHA,
        "seed": args.seed,
        "grid_points": len(engine.ANYTIME_GRID),
        "coverage_n1000_2000_sequences_every_look": cov,
        "widths": w,
        "drift": d,
        "drift_to_0.90_measured_only": d90,
        "verdicts": verdicts,
    }
    with open(args.output, "w", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
    print(json.dumps(verdicts))


if __name__ == "__main__":
    main()
