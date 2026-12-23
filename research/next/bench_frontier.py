"""Two REAL trade-offs. Which rule picks a cheap configuration without breaking the promised loss?

retries      tau2-bench. The agent is run again, up to r times, while the cheap check rejects its result. Loss: the
             result kept is wrong. Cost: number of runs. One population per recorded run.
compression  Text files of this repository at a fixed commit, classified by top folder with a small naive Bayes classifier. The file is
             shortened to its first tokens. Loss: the decision differs from the decision on the full file. This is a
             real text and a real compression, but the reader is a small classifier, not a language model.

For each population: units drawn with replacement, the rule picks, and the pick is judged on the whole population.
"""

import io
import math
import random
import re
import subprocess
import tarfile
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from common import engine, outcomes, save

E = engine("frontier")
DELTA, REPEATS = 0.05, 400
SOURCE = "dd4b5ab"  # fixed commit of this repository. The pilot archive was tried first: one folder only, no decision
ROOT = Path(__file__).resolve().parents[2]


def retries():
    for name, run in outcomes().items():
        losses, costs = [], []
        for most in (4, 3, 2, 1):  # safest first: more attempts
            wrong, used = [], []
            for truth, check in zip(run["truth"], run["proxy"]):
                kept = next((i for i in range(most) if check[i] == "1"), most - 1)
                wrong.append(int(truth[kept] == "0"))
                used.append(kept + 1)
            losses.append(wrong)
            costs.append(mean(used))
        yield name, losses, costs


def compression():
    tar = subprocess.run(
        ["git", "archive", SOURCE], cwd=ROOT, capture_output=True, check=True
    ).stdout
    files = []
    with tarfile.open(fileobj=io.BytesIO(tar)) as archive:
        for item in archive:
            if item.name.endswith((".py", ".ts", ".tsx", ".md", ".ps1")) and "/" in item.name:
                words = re.findall(
                    r"[A-Za-z_]{3,}", archive.extractfile(item).read().decode("utf-8", "replace")
                )
                if len(words) >= 50:
                    files.append((item.name.split("/")[0], words))
    common = {k for k, n in Counter(k for k, _ in files).items() if n >= 20}
    files = [f for f in files if f[0] in common]
    random.Random(7).shuffle(files)
    half = len(files) // 2
    seen = defaultdict(Counter)
    for label, words in files[:half]:
        seen[label].update(set(words))
    docs = Counter(label for label, _ in files[:half])
    size_of = {c: sum(seen[c].values()) for c in docs}
    vocabulary = len({w for c in docs for w in seen[c]})

    def decide(words):
        present = set(words)
        return max(
            sorted(docs),
            key=lambda c: (
                math.log(docs[c])
                + sum(
                    math.log((seen[c][w] + 0.1) / (size_of[c] + 0.1 * vocabulary)) for w in present
                )
            ),
        )

    kept, losses, costs = files[half:], [], []
    full = [decide(w) for _, w in kept]
    for size in (3200, 1600, 800, 400, 200, 100, 50, 25):
        losses.append([int(decide(w[:size]) != f) for (_, w), f in zip(kept, full)])
        costs.append(mean(min(size, len(w)) / len(w) for _, w in kept))
    info = {
        "files": len(kept),
        "classes": sorted(docs),
        "accuracy_full": mean(f == k[0] for f, k in zip(full, kept)),
    }
    return info, losses, costs


def rules(sample, limit, costs):
    n = len(sample[0])
    totals = [sum(r) for r in sample]
    cheap = sorted(range(len(sample)), key=costs.__getitem__)
    yield "observed_rate", next((i for i in cheap if totals[i] / n <= limit), None)
    # Conformal risk control correction applied to the best-looking configuration: controls an average, for one rule
    yield "corrected_rate", next((i for i in cheap if (totals[i] + 1) / (n + 1) <= limit), None)
    yield (
        "bonferroni",
        next((i for i in cheap if E.p_value(totals[i], n, limit) <= DELTA / len(sample)), None),
    )
    yield "frontier", E.frontier(sample, limit, DELTA)["chosen"]


def trial(seed, losses, costs, limit, units):
    rng = random.Random(seed)
    true = [mean(r) for r in losses]
    out = defaultdict(lambda: [0, 0, 0.0])
    for _ in range(REPEATS):
        drawn = [rng.randrange(len(losses[0])) for _ in range(units)]
        for name, pick in rules([[r[i] for i in drawn] for r in losses], limit, costs):
            o = out[name]
            o[0] += pick is not None and true[pick] > limit
            o[1] += pick is not None
            o[2] += costs[pick] if pick is not None else max(costs)
    return {
        k: {"broken": a / REPEATS, "answers": b / REPEATS, "mean_cost": round(c / REPEATS, 3)}
        for k, (a, b, c) in out.items()
    }


def main():
    per_run = {}
    for name, losses, costs in retries():
        true = [mean(r) for r in losses]
        limit = round(
            true[1] + 0.02, 3
        )  # placed between configurations so that a wrong pick is possible
        per_run[name] = {
            "loss_by_retries_4_3_2_1": [round(x, 4) for x in true],
            "cost_by_retries_4_3_2_1": [round(x, 3) for x in costs],
            "limit": limit,
            "rules": trial(f"20261223:{name}", losses, costs, limit, 114),
        }
    names = ("observed_rate", "corrected_rate", "bonferroni", "frontier")
    summary = {
        r: {
            "mean_broken": round(mean(v["rules"][r]["broken"] for v in per_run.values()), 4),
            "worst_broken": max(v["rules"][r]["broken"] for v in per_run.values()),
            "mean_answers": round(mean(v["rules"][r]["answers"] for v in per_run.values()), 4),
            "mean_cost": round(mean(v["rules"][r]["mean_cost"] for v in per_run.values()), 3),
        }
        for r in names
    }
    info, losses, costs = compression()
    save(
        "frontier",
        {
            "retries_real_agents": {"summary": summary, "runs": per_run},
            "compression_real_text_small_reader": info
            | {
                "tokens_kept": [3200, 1600, 800, 400, 200, 100, 50, 25],
                "true_loss": [round(mean(r), 4) for r in losses],
                "share_kept": [round(c, 4) for c in costs],
                "rules_by_limit": {
                    str(limit): trial(f"20261223:c{limit}", losses, costs, limit, 200)
                    for limit in (0.05, 0.1, 0.2)
                },
            },
        },
    )


if __name__ == "__main__":
    main()
