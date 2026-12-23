"""Section C of s3/PROTOCOLE.md. Can more votes of the same model still help? python bench_votes_ceiling.py

Real part: the first m answers of each unit are shown, the majority of all its answers is predicted.
"""

import json
import random
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from common import HERE, engine, save

SEED, ALPHA, SHOWN, REPEATS = 730017, 0.05, 3, 100
e = engine("horizon")


def bounds(counts, votes, alpha=ALPHA):
    got = e.horizon(counts, 1, alpha, votes=votes)
    return got["lower"], got["upper"], got["independent_guess"]


def fitted(counts, votes):
    """Beta law fitted by its first two moments, integrated on a grid."""
    m, n = len(counts) - 1, sum(counts)
    first = sum(j * c for j, c in enumerate(counts)) / (n * m)
    second = sum(j * (j - 1) * c for j, c in enumerate(counts)) / (n * m * (m - 1))
    spread, value = second - first**2, e._majority(votes)[0]
    if spread <= 1e-9 or not 0 < first < 1:
        return value(first)
    size = first * (1 - first) / spread - 1
    if size <= 0:
        return first
    grid = [(i + 0.5) / 2000 for i in range(2000)]
    w = [p ** (first * size - 1) * (1 - p) ** ((1 - first) * size - 1) for p in grid]
    return sum(a * value(p) for a, p in zip(w, grid)) / sum(w)


def coverage(job):
    name, law, tasks, votes = job
    rng, value = random.Random(f"{SEED}{job}"), e._majority(votes)[0]
    truth, inside, width = sum(w * value(p) for p, w in law), 0, 0.0
    for _ in range(REPEATS):
        counts = [0] * (SHOWN + 1)
        for p in rng.choices([p for p, _ in law], [w for _, w in law], k=tasks):
            counts[sum(rng.random() < p for _ in range(SHOWN))] += 1
        low, high, _ = bounds(counts, votes)
        inside += low <= truth <= high
        width += high - low
    return f"{name}, {tasks} tasks, {votes} votes", {
        "truth": round(truth, 4), "coverage": inside / REPEATS, "mean_width": round(width / REPEATS, 4)
    }  # fmt: skip


def real():
    path, out = HERE / "data" / "votes-local.jsonl", {}
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    groups = {"all_questions": rows} | {
        f: [r for r in rows if r["family"] == f] for f in sorted({r["family"] for r in rows})
    }
    for name, group in groups.items():
        right = [[int(a == r["truth"]) for a in r["answers"]] for r in group]
        counts = [0] * (SHOWN + 1)
        for r in right:
            counts[sum(r[:SHOWN])] += 1
        low, high, naive = bounds(counts, 9)
        far = bounds(counts, 99)
        out[name] = {
            "questions": len(group),
            "one_answer": round(mean(map(mean, right)), 4),
            "majority_of_9_measured": round(mean(sum(r) >= 5 for r in right), 4),
            "certified_9": [round(low, 4), round(high, 4)],
            "as_if_all_questions_were_equal": round(naive, 4),
            "beta_guess": round(fitted(counts, 9), 4),
            "certified_99": [round(far[0], 4), round(far[1], 4)],
        }
    return out


if __name__ == "__main__":
    laws = {
        "known_or_unknown": [(0.97, 0.6), (0.05, 0.4)],
        "all_equal": [(0.65, 1.0)],
        "near_one_half": [(0.45, 0.5), (0.55, 0.5)],
        "spread": [(i / 10, 0.1) for i in range(1, 11)],
    }
    jobs = [(n, law, t, v) for n, law in laws.items() for t in (100, 400) for v in (9, 99)]
    with ProcessPoolExecutor(5) as pool:
        synthetic = dict(pool.map(coverage, jobs))
    got = real()
    v = list(got.values())
    error = lambda key: round(mean(abs(r[key] - r["majority_of_9_measured"]) for r in v), 4)
    save("s3_votes_ceiling", {
        "data": "real, then synthetic coverage", "answers_shown": SHOWN, "alpha": ALPHA, "real": got,
        "inside_certified": sum(r["certified_9"][0] <= r["majority_of_9_measured"] <= r["certified_9"][1] for r in v),
        "groups": len(v),
        "mean_error": {"equal_questions": error("as_if_all_questions_were_equal"), "beta": error("beta_guess")},
        "synthetic": synthetic,
    })  # fmt: skip
