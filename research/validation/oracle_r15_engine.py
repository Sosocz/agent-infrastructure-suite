"""Independent oracle for the R15 engine (backend.engines.audit.ppr_certifies) — claude, 15/12.

Written without reading or importing the engine's arithmetic. Brute force over every defect count m:
prior Beta-Binomial(N, a, b) on M, likelihood of k defects in t draws without replacement
(hypergeometric), posterior by Bayes, PPR exclusion of m when posterior(m)/prior(m) <= alpha.
Certified iff every m > tolerance is excluded. Exact rationals throughout.

Run: python -m research.validation.oracle_r15_engine [cases]   (state on random cases)
     python -m research.validation.oracle_r15_engine plan      (checks_needed vs linear scan)
"""

import json
import random
import sys
from fractions import Fraction
from math import comb


def rising(x, n):
    out = 1
    for i in range(n):
        out *= x + i
    return out


def prior_pmf(N, a, b):
    # Beta-Binomial(N, a, b): C(N,m) a^(m) b^(N-m) / (a+b)^(N)  (rising factorials)
    den = rising(a + b, N)
    return [Fraction(comb(N, m) * rising(a, m) * rising(b, N - m), den) for m in range(N + 1)]


def oracle(N, tol, alpha, t, k, a=1, b=1):
    if k > tol:
        return "refuted"
    if N - (t - k) <= tol:  # even if every unchecked item were defective
        return "proved"
    prior = prior_pmf(N, a, b)
    like = [Fraction(comb(m, k) * comb(N - m, t - k), comb(N, t)) for m in range(N + 1)]
    z = sum(p * l for p, l in zip(prior, like, strict=True))
    excluded = all(like[m] <= alpha * z for m in range(tol + 1, N + 1) if prior[m] > 0)
    return "certified" if excluded else "continue"


def main(cases=3000, seed=20261215):
    from backend.engines.audit import ppr_certifies  # only the public result is compared

    rng = random.Random(seed)
    disagreements, counts = [], {}
    for _ in range(cases):
        N = rng.randint(2, 60)
        tol = rng.randint(0, N - 1)
        t = rng.randint(0, N)
        k = rng.randint(0, t)
        alpha = Fraction(rng.randint(1, 200), 1000)
        a, b = rng.choice(
            [
                (1, 1),
                (1, 1),
                (2, 5),
                (5, 2),
                (rng.randint(1, 50), rng.randint(1, 50)),
                (10**6, 10**6),
                (1, 10**6),
                (10**6, 1),
            ]
        )
        want = oracle(N, tol, alpha, t, k, a, b)
        got = ppr_certifies(N, tol, alpha, t, k, (a, b))
        counts[want] = counts.get(want, 0) + 1
        if want != got:
            disagreements.append(
                {
                    "N": N,
                    "tol": tol,
                    "alpha": str(alpha),
                    "t": t,
                    "k": k,
                    "prior": [a, b],
                    "oracle": want,
                    "engine": got,
                }
            )
    print(
        json.dumps(
            {
                "cases": cases,
                "seed": seed,
                "by_state": counts,
                "disagreements": len(disagreements),
                "first": disagreements[:5],
            },
            indent=1,
        )
    )
    return 1 if disagreements else 0


def plan_check(rows=120, seed=42):
    """checks_needed (bisection) against a linear scan of the oracle, plus monotonicity in t for fixed k."""
    from backend.engines.audit import checks_needed

    rng = random.Random(seed)
    bad, total = [], 0
    for _ in range(rows):
        N = rng.randint(5, 80)
        tol = rng.randint(0, N // 4)
        alpha = Fraction(rng.randint(1, 200), 1000)
        a, b = rng.choice([(1, 1), (2, 9), (1, 10**6), (rng.randint(1, 30), rng.randint(1, 30))])
        for k, got in checks_needed(N, tol, alpha, max_defects=3, prior=(a, b)).items():
            ok = [
                oracle(N, tol, alpha, t, k, a, b) in ("certified", "proved")
                for t in range(k, N - tol + k + 1)
            ]
            first = ok.index(True)
            total += 1
            if k + first != got or not all(ok[first:]):
                bad.append(
                    {
                        "N": N,
                        "tol": tol,
                        "alpha": str(alpha),
                        "k": k,
                        "prior": [a, b],
                        "engine": got,
                    }
                )
    print(json.dumps({"plan_rows": total, "plan_disagreements": len(bad), "first": bad[:5]}))
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        sys.exit(plan_check())
    sys.exit(main(*(int(x) for x in sys.argv[1:])))
