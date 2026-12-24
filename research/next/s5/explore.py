"""Exploration on Banking77 and CLINC150: which eight memories to show. No language model is called.

python s5/explore.py banking77 12      dataset, number of meanings
"""

import random
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
from embed import vectors

SEED, SHOWN = 5052026, 8


def world(name, classes, seed, steps):
    from sklearn.feature_extraction.text import TfidfVectorizer

    texts, meaning, v = vectors(name)
    rng = random.Random(f"{SEED}{name}{classes}{seed}")
    picked = {y: c for c, y in enumerate(rng.sample(sorted(set(meaning)), classes))}
    rows = [i for i, y in enumerate(meaning) if y in picked]
    rows = rng.sample(rows, min(steps, len(rows)))
    truth = np.array([picked[meaning[i]] for i in rows])
    words = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform(
        [texts[i] for i in rows]
    )
    moved = rng.sample(range(classes), classes // 2)
    after = np.arange(classes)
    after[moved] = moved[1:] + moved[:1]
    shown_after = np.array([rng.random() < 0.5 for _ in rows])
    return {
        "texts": [texts[i] for i in rows],
        "truth": truth,
        "after": after,
        "told": shown_after,
        "words": (words @ words.T).toarray(),
        "sense": v[rows] @ v[rows].T,
    }


def both(w):
    """Reciprocal rank fusion, Cormack and others 2009, k = 60."""
    rank = lambda s: np.argsort(np.argsort(-s, axis=1), axis=1)
    return 1 / (60 + rank(w["words"])) + 1 / (60 + rank(w["sense"]))


def play(w, sim, pick):
    n, change = len(w["truth"]), len(w["truth"]) // 2
    now = lambda i, t: w["after"][w["truth"][i]] if t >= change else w["truth"][i]
    code, at, state, out = np.full(n, -1), [], {}, []
    for t in range(n):
        have = np.array(at, int)
        good, view = now(t, t), pick(sim, have, code, t, state) if at else []
        votes = [code[j] for j in view]
        right = votes.count(good)
        old = sum(w["truth"][j] == w["truth"][t] and code[j] != good for j in view)
        known = bool((code[have] == good).any()) if at else False
        out.append(
            (
                right > old,
                right > 0,
                old > 0,
                known,
                max(votes, key=votes.count) == good if votes else False,
            )
        )
        if w["told"][t]:
            code[t] = good
            at.append(t)
    return np.array(out, float)


def nearest(sim, have, code, t, state):
    return have[np.argsort(-sim[t, have], kind="stable")[:SHOWN]]


def capped(most):
    """At most so many memories of one code: more codes are seen."""

    def pick(sim, have, code, t, state):
        view, seen = [], {}
        for j in have[np.argsort(-sim[t, have], kind="stable")]:
            if seen.get(code[j], 0) < most:
                seen[code[j]] = seen.get(code[j], 0) + 1
                view.append(j)
            if len(view) == SHOWN:
                break
        return view

    return pick


def aged(half):
    """Similarity divided by two every `half` tasks."""

    def pick(sim, have, code, t, state):
        s = np.maximum(sim[t, have], 0) * 0.5 ** ((t - have) / half)
        return have[np.argsort(-s, kind="stable")[:SHOWN]]

    return pick


def denied(k, then=nearest):
    """A memory is left out when its k nearest NEWER memories agree on another code (Wilson 1972, newer ones only)."""

    def pick(sim, have, code, t, state):
        kept = []
        for j in have[np.argsort(-sim[t, have], kind="stable")][:40]:
            newer = have[have > j]
            if len(newer) >= k:
                close = code[newer[np.argpartition(-sim[j, newer], k - 1)[:k]]]
                if (close == close[0]).all() and close[0] != code[j]:
                    continue
            kept.append(j)
        kept = np.array(kept, int)
        return then(sim, kept, code, t, state) if len(kept) else []

    return pick


def strikes(limit, then=nearest, sure=2):
    """A code whose memories mislead `limit` times in a row is retired: its memories older than the first miss are left out."""

    def pick(sim, have, code, t, state):
        run, born, seen = (
            state.setdefault("run", {}),
            state.setdefault("born", {}),
            state.setdefault("seen", 0),
        )
        for j in have[seen:]:  # memories stored since the last call, in order
            before = have[have < j]
            before = before[[k >= born.get(code[k], 0) for k in before]] if len(before) else before
            if not len(before):
                continue
            top = before[np.argsort(-sim[j, before], kind="stable")[:3]]
            said = max(code[top].tolist(), key=code[top].tolist().count)
            if said == code[j]:
                run.pop(said, None)
            elif code[top].tolist().count(said) >= min(sure, len(top)):
                run.setdefault(said, []).append(j)
                if len(run[said]) >= limit:
                    born[said] = run.pop(said)[0]
        state["seen"] = len(have)
        kept = have[[k >= born.get(code[k], 0) for k in have]]
        return then(sim, kept, code, t, state) if len(kept) else []

    return pick


def local(half, close=10):
    """Age counted in newer memories of the same corner: those among the `close` nearest of the memory itself."""

    def pick(sim, have, code, t, state):
        front = have[np.argsort(-sim[t, have], kind="stable")][:60]
        near = np.argsort(-sim[np.ix_(front, have)], axis=1)[:, 1 : close + 1]
        age = (have[near] > front[:, None]).sum(1)
        return front[
            np.argsort(-np.maximum(sim[t, front], 0) * 0.5 ** (age / half), kind="stable")[:SHOWN]
        ]

    return pick


ARMS = {
    "words": ("words", nearest), "sense": ("sense", nearest),
    "sense, age 150": ("sense", aged(150)), "sense, age 300": ("sense", aged(300)), "sense, age 600": ("sense", aged(600)),
    "local age 10": ("sense", local(10)), "local age 20": ("sense", local(20)), "local age 40": ("sense", local(40)),
    "3 strikes": ("sense", strikes(3)), "2 strikes, 3 of 3": ("sense", strikes(2, sure=3)), "3 strikes, 3 of 3": ("sense", strikes(3, sure=3)),
    "3 strikes, age 300": ("sense", strikes(3, aged(300))), "2 strikes of 3, age 300": ("sense", strikes(2, aged(300), 3)),
    "3 strikes of 3, age 300": ("sense", strikes(3, aged(300), 3)), "3 strikes of 3, age 600": ("sense", strikes(3, aged(600), 3)),
}  # fmt: skip


def main(name, classes, seeds=12, steps=600):
    got = {a: [] for a in ARMS}
    for s in range(seeds):
        w = world(name, classes, s, steps)
        w["both"] = both(w)
        for a, (sim, pick) in ARMS.items():
            got[a].append(play(w, w[sim], pick))
    print(
        f"{name}, {classes} meanings: clean view, before | after the change | right code shown | outdated shown | vote right (all); possible {np.mean(got['words'], 0)[:, 3].mean():.3f}"
    )
    for a, x in got.items():
        x = np.array(x)
        h = x.shape[1] // 2
        print(
            f"{a:34s} {x[:, :h, 0].mean():.3f} {x[:, h:, 0].mean():.3f} | {x[:, :, 1].mean():.3f} {x[:, h:, 2].mean():.3f} | {x[:, :, 4].mean():.3f}"
        )


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]))
