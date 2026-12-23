"""REAL outcomes (tau2-bench), then SYNTHETIC coverage.

Real check. Only the first m trials of each task are shown, m = 2 or 3. The bounds for k = 4 are compared with the
share of tasks solved 4 times out of 4. That share is itself measured on 50 or 114 tasks: it is not the exact truth.
Baselines: (mean)^k as if all tasks were equally hard, and a Beta law fitted by its first two moments.
"""

import random
from concurrent.futures import ProcessPoolExecutor
from math import prod
from statistics import mean

from common import engine, outcomes, save

E = engine("horizon")


def beta_fit(counts, k):
    m, n = len(counts) - 1, sum(counts)
    first = sum(j * c for j, c in enumerate(counts)) / (n * m)
    second = sum(j * (j - 1) * c for j, c in enumerate(counts)) / (n * m * (m - 1))
    spread = second - first**2
    if spread <= 1e-9 or first >= 1:
        return first**k
    size = first * (1 - first) / spread - 1
    if size <= 0:
        return first
    return prod((first * size + i) / (size + i) for i in range(k))


def identified(counts, k):
    """Bounds when the observed shares are taken as exact. Observed shares may fit no law at all: None."""
    try:
        r = E.horizon(counts, k, 0)
    except ValueError:
        return None
    return [round(r["lower"], 4), round(r["upper"], 4)]


def shown(run, m):
    counts = [0] * (m + 1)
    for t in run["truth"]:
        counts[t[:m].count("1")] += 1
    return counts


def coverage(job):
    seed, name, law, tasks, m, k = job
    rng, out = random.Random(seed), [0, 0.0]
    truth = sum(w * p**k for p, w in law)
    repeats = 150
    for _ in range(repeats):
        counts = [0] * (m + 1)
        for p in rng.choices([p for p, _ in law], [w for _, w in law], k=tasks):
            counts[sum(rng.random() < p for _ in range(m))] += 1
        r = E.horizon(counts, k, 0.05)
        out[0] += r["lower"] <= truth <= r["upper"]
        out[1] += r["upper"] - r["lower"]
    return f"{name},tasks={tasks},m={m},k={k}", {
        "truth": round(truth, 4),
        "coverage": round(out[0] / repeats, 3),
        "mean_width": round(out[1] / repeats, 3),
    }


def main():
    real = {}
    for m in (2, 3):
        rows = {}
        for name, run in outcomes().items():
            counts = shown(run, m)
            sure = E.horizon(counts, 4, 0.05)
            rows[name] = {
                "observed_4_of_4": round(mean(t == "1111" for t in run["truth"]), 4),
                "independent_guess": round(sure["independent_guess"], 4),
                "beta_guess": round(beta_fit(counts, 4), 4),
                "identified": identified(counts, 4),
                "confidence_95": [round(sure["lower"], 4), round(sure["upper"], 4)],
            }
        v = list(rows.values())
        real[f"trials_shown={m}"] = {
            "mean_error_independent": round(
                mean(abs(r["independent_guess"] - r["observed_4_of_4"]) for r in v), 4
            ),
            "mean_error_beta": round(
                mean(abs(r["beta_guess"] - r["observed_4_of_4"]) for r in v), 4
            ),
            "inside_confidence": sum(
                r["confidence_95"][0] <= r["observed_4_of_4"] <= r["confidence_95"][1] for r in v
            ),
            "independent_guess_inside_confidence": sum(
                r["confidence_95"][0] <= r["independent_guess"] <= r["confidence_95"][1] for r in v
            ),
            "mean_width_identified": round(
                mean(r["identified"][1] - r["identified"][0] for r in v if r["identified"]), 4
            ),
            "shares_fitting_no_law": sum(r["identified"] is None for r in v),
            "mean_width_confidence": round(
                mean(r["confidence_95"][1] - r["confidence_95"][0] for r in v), 4
            ),
            "runs": rows,
        }
    far = {}
    for name, run in outcomes().items():
        counts = shown(run, 4)
        far[name] = {
            str(k): {
                "identified": identified(counts, k),
                "confidence_95": [
                    round(E.horizon(counts, k, 0.05)[side], 4) for side in ("lower", "upper")
                ],
            }
            for k in (10, 30, 100)
        }
    laws = {
        "easy_or_hard": [(0.98, 0.7), (0.2, 0.3)],
        "all_equal": [(0.9, 1.0)],
        "spread": [(i / 10, 0.1) for i in range(1, 11)],
    }
    jobs = [
        (f"20261223:{n}:{tasks}:{m}:{k}", n, law, tasks, m, k)
        for n, law in laws.items()
        for tasks, m, k in ((100, 3, 10), (100, 5, 10), (400, 5, 10), (400, 5, 50))
    ]
    with ProcessPoolExecutor(6) as pool:
        synthetic = dict(pool.map(coverage, jobs))
    save(
        "horizon",
        {
            "real_first_trials_against_the_fourth": real,
            "real_extrapolation": far,
            "synthetic_coverage": synthetic,
        },
    )


if __name__ == "__main__":
    main()
