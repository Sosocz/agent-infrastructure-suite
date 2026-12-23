"""R15 benchmark: number of checks, cost and statistical risk of finite-population audits.

Every risk figure below is EXACT (rational arithmetic on the Markov chain of the audit, no
simulation), except the expected-check figures for N >= 1000 which use floating point on the same
exact chain. Synthetic populations only.
    .venv/Scripts/python research/r3/bench_r15.py
"""

import json
import sys
import time
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.engines.audit import (
    checks_needed,
    hypergeom_cdf,
    operating_characteristics,
    peeking_certifies,
    planned_certifies,
    ppr_certifies,
)

ALPHA = F(1, 20)
MDPI_LOOKS = (0.05, 0.10, 0.20, 0.35, 0.50, 0.65, 0.80)  # Hu et al. 2026 reference plan


def risk_sweep():
    """Probability of certifying a FALSE claim, every null count M > m0, exact."""
    worst, configs = F(0), 0
    for n in (20, 40, 60):
        for m0 in (0, 1, 2, 5):
            for alpha in (F(1, 20), F(1, 10)):
                for prior in ((1, 1), (1, 10), (1, 50)):
                    rule = lambda t, k: ppr_certifies(n, m0, alpha, t, k, prior)  # noqa: B023
                    for m in range(m0 + 1, n + 1):
                        r = operating_characteristics(n, m, rule)["certified"]
                        worst = max(worst, r / alpha)
                        configs += 1
    boundary = {}
    for n, m0 in ((200, 2), (200, 10)):
        rule = lambda t, k: ppr_certifies(n, m0, ALPHA, t, k)  # noqa: B023
        for m in (m0 + 1, m0 + 2, 2 * m0 + 2):
            boundary[f"N{n}_m0_{m0}_M{m}"] = float(
                operating_characteristics(n, m, rule)["certified"]
            )
    return {
        "null_configurations": configs,
        "max_risk_over_alpha": float(worst),
        "boundary_risks_alpha_0.05": boundary,
    }


def peeking():
    """Fixed-size exact test re-applied after every check vs used once."""
    out = {}
    for n, m0 in ((100, 0), (100, 2), (200, 2), (200, 5), (500, 5)):
        m = m0 + 1
        peek = operating_characteristics(n, m, lambda t, k: peeking_certifies(n, m0, ALPHA, t, k))  # noqa: B023
        size = next(t for t in range(1, n + 1) if hypergeom_cdf(n, m, t, 0) <= ALPHA)
        once = operating_characteristics(
            n,
            m,
            lambda t, k, n=n, m0=m0, size=size: planned_certifies(n, m0, ALPHA, t, k, (size,)),
            budget=size,
        )
        out[f"N{n}_m0_{m0}"] = {
            "peeking_risk": float(peek["certified"]),
            "single_look_risk": float(once["certified"]),
            "risk_limit": float(ALPHA),
        }
    return out


def designs(n, rate):
    m0 = int(rate * n)
    m1 = m0 + 1
    fixed0 = next(t for t in range(1, n + 1) if hypergeom_cdf(n, m1, t, 0) <= ALPHA)
    looks = tuple(sorted({max(1, round(x * n)) for x in MDPI_LOOKS}))
    q = max(rate / 5, 1 / n)  # assumed defect rate, fixed BEFORE the audit
    b = max(1, round((1 - q) / q))
    rules = {
        "ppr_uniform_prior": lambda t, k: ppr_certifies(n, m0, ALPHA, t, k),
        f"ppr_beta_1_{b}": lambda t, k: ppr_certifies(n, m0, ALPHA, t, k, (1, b)),
        "planned_7_looks_bonferroni": lambda t, k: planned_certifies(n, m0, ALPHA, t, k, looks),
        "single_look_c0": lambda t, k: planned_certifies(n, m0, ALPHA, t, k, (fixed0,)),
    }
    budgets = {"single_look_c0": fixed0, "planned_7_looks_bonferroni": max(looks)}
    rows = {}
    for name, rule in rules.items():
        row = {}
        for true_m in sorted({0, m0 // 4, m0 // 2, m0}):
            oc = operating_characteristics(n, true_m, rule, budget=budgets.get(name), exact=False)
            row[f"M{true_m}"] = {
                "expected_checks": round(oc["expected_checks"], 1),
                "escalation_probability": round(oc["escalated"], 4),
            }
        rows[name] = row
    return {
        "N": n,
        "tolerance_defects": m0,
        "risk_limit": float(ALPHA),
        "single_look_size_c0": fixed0,
        "planned_looks": list(looks),
        "designs": rows,
        "exhaustive_checks": n,
    }


def large_tables():
    out = {}
    for n, rate in ((10_000, 0.01), (10_000, 0.05), (100_000, 0.01)):
        m0 = int(rate * n)
        started = time.perf_counter()
        uniform = checks_needed(n, m0, ALPHA, max_defects=2)
        b = round((1 - rate / 5) / (rate / 5))
        tuned = checks_needed(n, m0, ALPHA, max_defects=2, prior=(1, b))
        fixed0 = next(t for t in range(1, n + 1) if hypergeom_cdf(n, m0 + 1, t, 0) <= ALPHA)
        out[f"N{n}_rate{rate}"] = {
            "single_look_c0": fixed0,
            "ppr_uniform": uniform,
            f"ppr_beta_1_{b}": tuned,
            "seconds": round(time.perf_counter() - started, 1),
        }
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    results = {
        "risk_sweep_exact": risk_sweep(),
        "peeking_exact": peeking(),
        "designs_N1000_rate1pct": designs(1000, 0.01),
        "designs_N1000_rate5pct": designs(1000, 0.05),
        "checks_needed_large": large_tables(),
    }
    path = Path(__file__).with_name("bench_r15.json")
    path.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
