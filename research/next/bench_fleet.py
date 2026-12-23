"""REAL outcomes (tau2-bench). Do different agents fail on the same tasks? A measurement, not an engine.

Kish effective number of voters k / (1 + (k - 1) * mean correlation), the measure of "Nine Judges, Two Effective Votes"
(arXiv 2605.29800), on agent failures instead of judge errors. Correlation is taken between trial 0 of one agent and
trial 0 of another. "Same agent" uses two trials of one agent: the correlation that only comes from the task.
Runs of one domain share their tasks. Domains are kept apart. Configurations of one model count as one model.
"""

from itertools import combinations
from statistics import mean

from common import outcomes, save


def phi(a, b):
    ma, mb = mean(a), mean(b)
    spread = (ma * (1 - ma) * mb * (1 - mb)) ** 0.5
    return (mean(x * y for x, y in zip(a, b)) - ma * mb) / spread if spread else None


def main():
    domains = {}
    for name, run in outcomes().items():
        model, domain, setup = name.rsplit("_", 2)
        if setup == "default":  # one configuration per model
            domains.setdefault(domain, {})[model] = run["truth"]
    out = {}
    for domain, runs in sorted(domains.items()):
        if len(runs) < 3:
            continue
        fail = {m: [int(t[0] == "0") for t in r] for m, r in runs.items()}
        pairs = [phi(fail[a], fail[b]) for a, b in combinations(fail, 2)]
        same = [
            phi([int(t[0] == "0") for t in r], [int(t[1] == "0") for t in r]) for r in runs.values()
        ]
        pairs, same = [p for p in pairs if p is not None], [p for p in same if p is not None]
        k, r = len(runs), mean(pairs)
        guess = 1.0
        for f in fail.values():
            guess *= mean(f)
        out[domain] = {
            "models": sorted(runs),
            "tasks": len(next(iter(runs.values()))),
            "mean_correlation_between_models": round(r, 4),
            "mean_correlation_same_model": round(mean(same), 4),
            "effective_models": round(k / (1 + (k - 1) * r), 2),
            "all_fail_observed": round(mean(all(t) for t in zip(*fail.values())), 4),
            "all_fail_if_independent": round(guess, 4),
        }
    save("fleet", {"data": "real", "domains": out})


if __name__ == "__main__":
    main()
