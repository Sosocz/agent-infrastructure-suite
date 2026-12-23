"""Section I of s3/PROTOCOLE.md. SYNTHETIC streams, then the tasks of the real memory experiment. python bench_forget.py"""

import random
from statistics import mean

from common import engine, save

E, SEED = engine("forget"), 730017


def stream(rng, n, change, noise=0.0, band=False):
    """Threshold rule reversed at `change`. band: the true rule is an interval, outside the declared family."""
    c, out = rng.uniform(0.2, 0.8), []
    for t in range(n):
        x = round(rng.random(), 4)
        side = int(abs(x - c) < 0.15) if band else int((x > c) != (t >= change))
        out.append((x, side ^ (rng.random() < noise)))
    return out


def compare(make, runs=60, n=200):
    """The memory is purged after every task. Asked at each step: ten questions, full memory against small one."""
    kept, different, asked, right_small, truth_known = [], 0, 0, 0, 0
    for r in range(runs):
        rng = random.Random(f"{SEED}{r}")
        eps, small, dates = make(rng, n), [], []
        for t, e in enumerate(eps):
            x, side = e
            if t:  # the next task is asked before its result is known
                b = E.answer(small, dates, x)
                right_small += b == side
                truth_known += 1
                if t % 10 == 0:
                    for _ in range(10):
                        q = round(rng.random(), 4)
                        a = E.answer(eps[:t], list(range(t)), q)
                        asked += 1
                        different += a != E.answer(small, dates, q)
            small, dates = [*small, e], [*dates, t]
            keep = E.live(small)
            small, dates = [small[i] for i in keep], [dates[i] for i in keep]
            kept.append(len(small))
    return {
        "episodes_seen": n, "mean_kept": round(mean(kept), 2), "most_kept": max(kept),
        "answers_compared": asked, "answers_changed_by_deletion": different,
        "next_task_answered_right": round(right_small / truth_known, 4),
    }  # fmt: skip


if __name__ == "__main__":
    save("s3_forget", {
        "data": "synthetic",
        "cases": {
            "one rule": compare(lambda r, n: stream(r, n, n)),
            "rule reversed halfway": compare(lambda r, n: stream(r, n, n // 2)),
            "5% of wrong labels": compare(lambda r, n: stream(r, n, n, noise=0.05)),
            "true rule outside the declared family": compare(lambda r, n: stream(r, n, n, band=True)),
        },
        "undeclared_question": "How many episodes have been seen? The full memory knows, the small one cannot.",
    })  # fmt: skip
