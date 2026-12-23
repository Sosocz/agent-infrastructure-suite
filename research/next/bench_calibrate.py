"""REAL outcomes (tau2-bench). Coverage and width of four 95% intervals for the true rate of a judged batch.

Population: the 200 or 456 trials of one run. Judge: "every reference action matched". Truth: official reward.
The truth of every trial is known here, so coverage is measured, not assumed. Label budget: 60 per batch.
"""

import random
from math import sqrt
from statistics import NormalDist, mean

from common import engine, outcomes, save

E = engine("calibrate")
ALPHA, BUDGET, REPEATS = 0.05, 60, 400
Z = NormalDist().inv_cdf(1 - ALPHA / 2)


def clip(center, half):
    return max(0.0, center - half), min(1.0, center + half)


def intervals(rng, truth, judge):
    total = len(truth)
    share = sum(judge) / total
    yield "judge_only", clip(share, Z * sqrt(share * (1 - share) / total))
    drawn = rng.sample(range(total), BUDGET)
    hits = sum(truth[i] for i in drawn)
    yield "labels_only_exact", tuple(b / total for b in E.bounds(total, BUDGET, hits, ALPHA / 2))
    gaps = [truth[i] - judge[i] for i in drawn]
    m = mean(gaps)
    var = sum((g - m) ** 2 for g in gaps) / (BUDGET - 1)
    yield "prediction_powered_clt", clip(share + m, Z * sqrt(var / BUDGET * (1 - BUDGET / total)))
    groups = [[i for i in range(total) if judge[i] == v] for v in (0, 1)]
    counts = E.allocate([len(g) for g in groups], BUDGET)
    strata = [
        {"size": len(g), "labelled": n, "successes": sum(truth[i] for i in rng.sample(g, n))}
        for g, n in zip(groups, counts)
    ]
    yield "calibrate_exact", E.certify(strata, ALPHA)


def main():
    rng, runs = random.Random(20261223), {}
    for name, run in outcomes().items():
        truth = [int(b) for task in run["truth"] for b in task]
        judge = [int(b == "1") for task in run["proxy"] for b in task]
        rate = mean(truth)
        cells = {}
        for _ in range(REPEATS):
            for method, (lo, hi) in intervals(rng, truth, judge):
                c = cells.setdefault(method, [0, 0.0])
                c[0] += lo - 1e-12 <= rate <= hi + 1e-12
                c[1] += hi - lo
        runs[name] = {
            "true_rate": round(rate, 4),
            "judge_rate": round(mean(judge), 4),
            "judge_errors": round(mean(t != j for t, j in zip(truth, judge)), 4),
        } | {
            k: {"coverage": c / REPEATS, "width": round(w / REPEATS, 4)}
            for k, (c, w) in cells.items()
        }
    methods = ("judge_only", "labels_only_exact", "prediction_powered_clt", "calibrate_exact")
    summary = {
        m: {
            "mean_coverage": round(mean(r[m]["coverage"] for r in runs.values()), 4),
            "worst_coverage": min(r[m]["coverage"] for r in runs.values()),
            "runs_below_95": sum(r[m]["coverage"] < 0.95 for r in runs.values()),
            # 400 repeats: standard error about 0.011, so 0.95 minus noise is not a failure.
            "runs_below_90": sum(r[m]["coverage"] < 0.90 for r in runs.values()),
            "mean_width": round(mean(r[m]["width"] for r in runs.values()), 4),
        }
        for m in methods
    }
    narrower = [
        n
        for n, r in runs.items()
        if r["calibrate_exact"]["width"] < r["labels_only_exact"]["width"]
    ]
    # Same data, second question: does pass@1 predict "all four trials succeed"?
    repeated = {}
    for name, run in outcomes().items():
        p = mean(int(b) for t in run["truth"] for b in t)
        repeated[name] = {
            "pass_1": round(p, 4),
            "independent_guess_pass_4": round(p**4, 4),
            "observed_pass_4": round(mean(t == "1111" for t in run["truth"]), 4),
        }
    save(
        "calibrate",
        {
            "data": "real",
            "summary": summary,
            "narrower_than_labels_only": len(narrower),
            "wider_than_labels_only": sorted(set(runs) - set(narrower)),
            "runs": runs,
            "pass_k": repeated,
            "pass_k_mean_gap": round(
                mean(
                    r["observed_pass_4"] - r["independent_guess_pass_4"] for r in repeated.values()
                ),
                4,
            ),
        },
    )


if __name__ == "__main__":
    main()
