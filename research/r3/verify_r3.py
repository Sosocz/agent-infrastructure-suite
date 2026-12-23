"""Independent counter-check of ChatGPT R3 (R14/R15). Does not import the R3 reference program.

1. The 2 924 finite-population crossing risks, recomputed exactly two ways:
   (a) Markov chain of backend.engines.audit + its own hypergeometric CDF;
   (b) brute force over every arrangement of the K defect labels (N <= 10), no Markov chain.
2. Bernoulli crossing probabilities (repeated fixed alpha vs alpha_t = alpha / (t(t+1))), exact
   integer arithmetic instead of floating-point mass propagation.
3. Zero-defect sample sizes and their minimality, CP figures for 5/100 at several guarantees.
4. Checks needed at equal (time-uniform) guarantee: R3 alpha-spending vs PPR, and fixed-size plans.
    .venv/Scripts/python research/r3/verify_r3.py            # writes verify_r3.json, r3_crossings.json
"""

import json
import math
import sys
import time
from fractions import Fraction as F
from itertools import combinations
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.engines.audit import (
    checks_needed,
    hypergeom_cdf,
    operating_characteristics,
    planned_certifies,
    ppr_certifies,
    spending_certifies,
)

ALPHA = F(1, 20)
HERE = Path(__file__).parent


def rejects(n, k0, t, x):
    """R3 rule: reject H0: K >= k0 at look t if P(X_t <= x | k0) <= alpha / (t (t + 1))."""
    return t > 0 and hypergeom_cdf(n, k0, t, x) <= ALPHA / (t * (t + 1))


def crossing_markov(n, k, k0):
    rule = lambda t, x: "certified" if rejects(n, k0, t, x) else "continue"
    return operating_characteristics(n, k, rule)["certified"]


def crossing_brute(n, k, k0):
    crossed = 0
    for positions in combinations(range(n), k):
        defect = set(positions)
        x = 0
        for t in range(1, n + 1):
            x += (t - 1) in defect
            if rejects(n, k0, t, x):
                crossed += 1
                break
    return F(crossed, comb(n, k))


def finite_population():
    values, worst, count, brute_checked, brute_mismatch = {}, F(0), 0, 0, 0
    for n in range(2, 26):
        for k0 in range(1, n + 1):
            for k in range(k0, n + 1):
                p = crossing_markov(n, k, k0)
                values[f"{n},{k0},{k}"] = str(p)
                worst = max(worst, p)
                count += 1
                if n <= 10:
                    brute_checked += 1
                    brute_mismatch += crossing_brute(n, k, k0) != p
    (HERE / "r3_crossings.json").write_text(json.dumps(values, indent=0), encoding="utf-8")
    above = sum(F(v) > ALPHA for v in values.values())
    nonzero = sum(F(v) > 0 for v in values.values())
    return {
        "cases": count,
        "worst": str(worst),
        "worst_float": float(worst),
        "above_alpha": above,
        "cases_with_nonzero_risk": nonzero,
        "brute_force_cases_N_le_10": brute_checked,
        "brute_force_mismatches": brute_mismatch,
    }


def bernoulli(horizon, spending):
    """Exact: p = 1/20. Weights scaled by 20^t are integers: w[x] counts 19^(t-x) per path."""
    mass = [1]
    for t in range(1, horizon + 1):
        mass = [
            19 * (mass[x] if x < len(mass) else 0) + (mass[x - 1] if x else 0) for x in range(t + 1)
        ]
        # P(X_t <= x) * 20^t = sum_{j<=x} C(t,j) 19^(t-j). Reject while it is <= level * 20^t.
        scale = 20**t
        cdf = 0
        for x in range(t + 1):
            cdf += comb(t, x) * 19 ** (t - x)
            rejected = (20 * t * (t + 1) * cdf <= scale) if spending else (20 * cdf <= scale)
            if not rejected:
                break
            mass[x] = 0
    return F(20**horizon - sum(mass), 20**horizon)


def zero_sample(n, k0):
    size = next(t for t in range(1, n + 1) if hypergeom_cdf(n, k0, t, 0) <= ALPHA)
    return {
        "N": n,
        "K0": k0,
        "n": size,
        "p": float(hypergeom_cdf(n, k0, size, 0)),
        "n_minus_1_insufficient": hypergeom_cdf(n, k0, size - 1, 0) > ALPHA,
    }


def binom_cdf(k, n, p):
    return sum(comb(n, j) * p**j * (1 - p) ** (n - j) for j in range(k + 1))


def cp_upper(k, n, level):
    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if binom_cdf(k, n, mid) > level else (lo, mid)
    return hi


def checks_table():
    rows = {}
    for n, k0 in ((1000, 11), (1000, 51), (10_000, 101), (10_000, 501)):
        m0 = k0 - 1
        started = time.perf_counter()

        def first(rule, k, n=n):
            return next((t for t in range(k, n + 1) if rule(t, k) in ("certified", "proved")), None)

        b = round((1 - m0 / n / 5) / (m0 / n / 5))
        rows[f"N{n}_K0_{k0}"] = {
            "single_look_fixed_n_k0": zero_sample(n, k0)["n"],
            "r3_alpha_spending": {
                k: first(lambda t, x, n=n, m0=m0: spending_certifies(n, m0, ALPHA, t, x), k)
                for k in range(3)
            },
            "ppr_uniform": checks_needed(n, m0, ALPHA, max_defects=2),
            f"ppr_beta_1_{b}": checks_needed(n, m0, ALPHA, max_defects=2, prior=(1, b)),
            "seconds": round(time.perf_counter() - started, 1),
        }
    return rows


def expected_checks():
    n, out = 1000, {}
    for k0 in (11, 51):
        m0 = k0 - 1
        b = round((1 - m0 / n / 5) / (m0 / n / 5))
        size = zero_sample(n, k0)["n"]
        rules = {
            "r3_alpha_spending": (
                lambda t, x, n=n, m0=m0: spending_certifies(n, m0, ALPHA, t, x),
                None,
            ),
            "ppr_uniform": (lambda t, x, n=n, m0=m0: ppr_certifies(n, m0, ALPHA, t, x), None),
            f"ppr_beta_1_{b}": (lambda t, x: ppr_certifies(n, m0, ALPHA, t, x, (1, b)), None),  # noqa: B023
            "single_look": (lambda t, x: planned_certifies(n, m0, ALPHA, t, x, (size,)), size),  # noqa: B023
        }
        table = {}
        for name, (rule, budget) in rules.items():
            table[name] = {}
            for m in sorted({0, m0 // 4, m0 // 2, m0}):
                oc = operating_characteristics(n, m, rule, budget=budget, exact=False)
                table[name][f"M{m}"] = (round(oc["expected_checks"], 1), round(oc["escalated"], 4))
        out[f"N{n}_K0_{k0}"] = table
    return out


def boundary_risk():
    out = {}
    for n, k0 in ((200, 3), (200, 11)):
        m0 = k0 - 1
        out[f"N{n}_K0_{k0}"] = {
            "r3_alpha_spending": float(
                operating_characteristics(
                    n, k0, lambda t, x, n=n, m0=m0: spending_certifies(n, m0, ALPHA, t, x)
                )["certified"]
            ),
            "ppr_uniform": float(
                operating_characteristics(
                    n, k0, lambda t, x, n=n, m0=m0: ppr_certifies(n, m0, ALPHA, t, x)
                )["certified"]
            ),
        }
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    started = time.perf_counter()
    results = {"finite_population_2924": finite_population()}
    results["bernoulli_exact"] = {
        str(h): {
            "repeated_fixed_alpha": float(bernoulli(h, False)),
            "alpha_spending": bernoulli(h, True),
        }
        for h in (100, 1000)
    }
    for row in results["bernoulli_exact"].values():
        s = row["alpha_spending"]
        row["alpha_spending"] = {
            "exact": str(s) if s == 0 else f"{float(s):.6e}",
            "is_zero": s == 0,
        }
    results["zero_defect_sizes"] = [zero_sample(10_000, k0) for k0 in (10, 100, 500)]
    alpha_100 = 6 * 0.05 / (math.pi**2 * 100**2)
    results["cp_5_of_100_upper"] = {
        "fixed_n_one_sided_95": cp_upper(5, 100, 0.05),
        "fixed_n_two_sided_95": cp_upper(5, 100, 0.025),
        "anytime_union_alpha_n_two_sided": cp_upper(5, 100, alpha_100 / 2),
        "alpha_n_at_100": alpha_100,
    }
    results["checks_needed_equal_guarantee"] = checks_table()
    results["expected_checks_N1000"] = expected_checks()
    results["boundary_risk_exact"] = boundary_risk()
    results["seconds"] = round(time.perf_counter() - started, 1)
    (HERE / "verify_r3.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
