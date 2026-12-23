"""Independent counter-expertise of R14 (uniform-mixture confidence sequence), T41.

Imports nothing from research/benchmarks/r14.py. Checks:
1. Q = integral of q^k (1-q)^(n-k) = 1 / ((n+1) C(n,k)), exactly (Fraction, Beta function).
2. Mixture interval widths of every cell in r14.json, recomputed with decimal at 60 digits and
   bisection on the exact log ratio, against the recorded values (5 decimals).
3. "Narrower in all original cells": recomputed against the recorded baselines.
4. First-exit probabilities by attempt 256 at p = 1/100, 1/20, 1/2: exact rational dynamic
   programme written here (survivor masses as Fractions), against the recorded exact values;
   plus a Monte Carlo estimate with a binomial 99.9% band, as a check of a different nature.
5. Ville's bound: every first-exit probability must be below 1/20 (here, at every horizon <= 256).
"""

import json
import math
import random
from decimal import Decimal, getcontext
from fractions import Fraction
from functools import cache
from pathlib import Path

getcontext().prec = 60
ROOT = Path(__file__).resolve().parents[2]
RECORDED = json.loads((ROOT / "research" / "benchmarks" / "r14.json").read_text())
THRESHOLD = 20


def beta_integral(n, k):
    # B(k+1, n-k+1) = k! (n-k)! / (n+1)!
    return Fraction(math.factorial(k) * math.factorial(n - k), math.factorial(n + 1))


def check_integral():
    bad = 0
    for n in range(40):
        for k in range(n + 1):
            if beta_integral(n, k) != Fraction(1, (n + 1) * math.comb(n, k)):
                bad += 1
    return {"cases": sum(n + 1 for n in range(40)), "mismatches": bad}


@cache
def log_q(n, k):
    return -Decimal(n + 1).ln() - Decimal(math.comb(n, k)).ln()


def log_ratio(n, k, p):
    """log(Q / L(p)); inside the interval iff < log 20."""
    log_l = (k * p.ln() if k else 0) + ((n - k) * (1 - p).ln() if n - k else 0)
    return log_q(n, k) - log_l


def bound(n, k, lo, hi, inside_at_lo):
    target = Decimal(THRESHOLD).ln()
    for _ in range(110):  # interval below 1e-33
        mid = (lo + hi) / 2
        if (log_ratio(n, k, mid) < target) == inside_at_lo:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def mixture_width(n, k):
    tiny = Decimal(10) ** -40
    center = min(max(Decimal(k) / n, tiny), 1 - tiny)
    lower = Decimal(0) if k == 0 else bound(n, k, Decimal(0), center, False)
    upper = Decimal(1) if k == n else bound(n, k, center, Decimal(1), True)
    return upper - lower


def check_widths():
    rows, worst, ranking = [], 0.0, []
    for cell, values in RECORDED["widths"].items():
        k, n = map(int, cell.split("/"))
        mine = float(mixture_width(n, k))
        diff = abs(mine - values["uniform_mixture"])
        worst = max(worst, diff)
        others = [v for key, v in values.items() if key != "uniform_mixture" and v is not None]
        ranking.append((cell, values["uniform_mixture"] < min(others) if others else None))
        rows.append(
            {"cell": cell, "recomputed": round(mine, 6), "recorded": values["uniform_mixture"]}
        )
    return {"cells": rows, "max_abs_difference": worst, "mixture_narrowest": dict(ranking)}


def first_exit(p, horizon):
    """Exact probability that Q/L(p) >= 20 at some n <= horizon (first exit counted once)."""
    survivors = {0: Fraction(1)}  # k -> probability mass of paths still inside, at length n
    exited, by_n = Fraction(0), []
    for n in range(1, horizon + 1):
        nxt = {}
        for k, mass in survivors.items():
            nxt[k + 1] = nxt.get(k + 1, 0) + mass * p
            nxt[k] = nxt.get(k, 0) + mass * (1 - p)
        survivors = {}
        for k, mass in nxt.items():
            # outside iff 1 >= 20 (n+1) C(n,k) p^k (1-p)^(n-k)
            if 1 >= THRESHOLD * (n + 1) * math.comb(n, k) * p**k * (1 - p) ** (n - k):
                exited += mass
            else:
                survivors[k] = mass
        by_n.append(exited)
    return exited, by_n


def monte_carlo(p, horizon, runs, seed):
    rng = random.Random(seed)
    limit = math.log(THRESHOLD)
    log_comb = [[0.0] * (n + 1) for n in range(horizon + 1)]
    for n in range(horizon + 1):
        for k in range(n + 1):
            log_comb[n][k] = math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
    lp, lq = math.log(p), math.log(1 - p)
    hits = 0
    for _ in range(runs):
        k = 0
        for n in range(1, horizon + 1):
            k += rng.random() < p
            if -math.log(n + 1) - log_comb[n][k] - (k * lp + (n - k) * lq) >= limit:
                hits += 1
                break
    return hits / runs


def check_first_exit():
    out = {}
    for label in RECORDED["first_exit_by_256"]:
        a, b = map(int, label.split("/"))
        p = Fraction(a, b)
        exact, by_n = first_exit(p, 256)
        recorded = Fraction(RECORDED["first_exit_by_256"][label]["exact"])
        runs = 20000
        estimate = monte_carlo(float(p), 256, runs, seed=a * 1000 + b)
        sd = math.sqrt(float(exact) * (1 - float(exact)) / runs)
        out[label] = {
            "exact": float(exact),
            "identical_to_recorded": exact == recorded,
            "below_ville_at_every_n": all(x < Fraction(1, THRESHOLD) for x in by_n),
            "monte_carlo": estimate,
            "monte_carlo_within_3_3_sd": abs(estimate - float(exact)) <= 3.3 * sd,
        }
    return out


if __name__ == "__main__":
    report = {
        "integral": check_integral(),
        "widths": check_widths(),
        "first_exit_by_256": check_first_exit(),
    }
    (Path(__file__).with_name("r14_counter.json")).write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
