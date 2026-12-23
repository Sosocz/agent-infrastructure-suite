"""E1 of s4/PROTOCOLE.md with an agent that needs no language model: the vote of the nearest remembered messages.

Real customer messages, opaque codes. Run with s4/requirements.txt (scikit-learn): python bench_equilibrium.py
"""

import json
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

import numpy as np
from common import HERE, engine, save
from sklearn.feature_extraction.text import TfidfVectorizer

SEED, CLASSES, MEMORY, NEAR, TASKS, REPEATS = 4042026, 20, 300, 8, 1500, 8
GRID, SHARES, STARTS = [i / 10 for i in range(11)], [0.0, 0.02, 0.05, 0.1, 0.2, 0.4], [1.0, 0.2]
E = engine("equilibrium")


def world(name, seed):
    """Texts and codes in a random order, similarity between all of them."""
    texts = json.loads((HERE / f"data/{name}.json").read_text("utf-8"))["texts"]
    rng = random.Random(f"{SEED}{name}{seed}")
    rows = [(t, c) for c, y in enumerate(rng.sample(sorted(texts), CLASSES)) for t in texts[y]]
    rng.shuffle(rows)
    m = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform([t for t, _ in rows])
    return [c for _, c in rows], (m @ m.T).toarray(), rng


def answer(memory, near, rng):
    """memory: {text: stored code}. Vote of the nearest entries, the nearest one breaking ties."""
    kept = near[np.isin(near, list(memory))][:NEAR]
    votes = Counter(memory[i] for i in kept)
    top = max(votes.values())
    return next(memory[i] for i in kept if votes[memory[i]] == top)


def wrong(code, rng):
    return rng.choice([c for c in range(CLASSES) if c != code])


def one(job):
    name, seed = job
    codes, sim, rng = world(name, seed)
    np.fill_diagonal(sim, -1)
    near = np.argsort(-sim, axis=1, kind="stable")
    curve = []
    for q in GRID:  # memories spoiled at random
        good = []
        for _ in range(3):
            pick = rng.sample(range(len(codes)), MEMORY + 200)
            memory = {
                i: codes[i] if rng.random() < q else wrong(codes[i], rng) for i in pick[:MEMORY]
            }
            good += [answer(memory, near[i], rng) == codes[i] for i in pick[MEMORY:]]
        curve.append(mean(good))
    ends = {}
    for start in STARTS:
        for v in SHARES:
            order = rng.sample(range(len(codes)), len(codes))
            stored = {
                i: codes[i] if rng.random() < start else wrong(codes[i], rng)
                for i in order[:MEMORY]
            }
            line, right = order[:], []
            for t in range(TASKS):  # texts come back in the same order once all have been seen
                i = line[(MEMORY + t) % len(line)]
                stored.pop(i, None)
                got = answer(stored, near[i], rng)
                right.append(got == codes[i])
                stored[i] = codes[i] if rng.random() < v else got
                while len(stored) > MEMORY:
                    stored.pop(next(iter(stored)))
            ends[f"{start} {v}"] = mean(right[-400:])
    return name, curve, ends


def main():
    jobs = [(n, s) for n in ("banking77", "clinc150") for s in range(REPEATS)]
    with ProcessPoolExecutor(5) as pool:
        got = list(pool.map(one, jobs))
    out = {}
    for name in ("banking77", "clinc150"):
        mine = [g for g in got if g[0] == name]
        curve = [[q, mean(g[1][k] for g in mine)] for k, q in enumerate(GRID)]
        rows = {}
        for start in STARTS:
            for v in SHARES:
                seen = [g[2][f"{start} {v}"] for g in mine]
                predicted = E.line(curve, E.settle_at(curve, v, start))
                rows[f"start {start:.0%}, verified {v:.0%}"] = {"predicted": round(predicted, 4), "observed": round(mean(seen), 4), "gap": round(mean(seen) - predicted, 4), "lowest": round(min(seen), 4), "highest": round(max(seen), 4)}  # fmt: skip
        out[name] = {"curve": {f"{q:.1f}": {"success": round(f, 4)} for q, f in curve}, "ends": rows, "largest_gap": round(max(abs(r["gap"]) for r in rows.values()), 4)}  # fmt: skip
    save("s4_equilibrium", {
        "data": "real", "source": "Banking77 (CC-BY-4.0) and CLINC150 (CC-BY-3.0), codes replaced", "agent": "vote of the 8 nearest messages, no language model",
        "memory": MEMORY, "tasks": TASKS, "classes": CLASSES, "repeats": REPEATS, "sets": out,
        "E1": {"holds": all(o["largest_gap"] <= 0.05 for o in out.values())},
    })  # fmt: skip


if __name__ == "__main__":
    main()
