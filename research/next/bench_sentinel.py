"""Section E2a of s3/PROTOCOLE.md, SYNTHETIC, then REAL agent runs put end to end. python bench_sentinel.py"""

import math
import random
from concurrent.futures import ProcessPoolExecutor
from statistics import mean, median

from common import engine, outcomes, save

E = engine("sentinel")
SEED, LIMIT, EVERY, LONG = 730017, 0.1, 500, 5000


class Window:
    """Rolling mean of 50 losses against the limit plus two standard errors."""

    def __init__(self, limit, _):
        self.limit, self.last = limit, []

    def see(self, x):
        self.last = [*self.last[-49:], x]
        n = len(self.last)
        return n == 50 and sum(self.last) / n > self.limit + 2 * math.sqrt(
            self.limit * (1 - self.limit) / n
        )


def cusum(worse):
    """Page's rule, told the exact degraded rate. Same bound on false alarms: threshold log(every)."""

    class Cusum:
        def __init__(self, limit, every):
            self.up, self.down = math.log(worse / limit), math.log((1 - worse) / (1 - limit))
            self.sum, self.top = 0.0, math.log(every)

        def see(self, x):
            self.sum = max(0.0, self.sum) + (self.up if x else self.down)
            return self.sum >= self.top

    return Cusum


def first_alarm(rule, losses):
    return next((t for t, x in enumerate(losses, 1) if rule.see(x)), None)


def job(args):
    kind, worse, _ = args
    rng = random.Random(f"{SEED}{args}")
    rules = {
        "sentinel": E.Sentinel,
        "rolling_mean_of_50": Window,
        "cusum_told_the_new_rate": cusum(worse or 0.3),
    }
    if kind == "quiet":
        losses = [int(rng.random() < LIMIT) for _ in range(LONG)]
        return {k: first_alarm(r(LIMIT, EVERY), losses) or LONG for k, r in rules.items()}
    before = [int(rng.random() < 0.05) for _ in range(200)]
    after = [int(rng.random() < worse) for _ in range(LONG)]
    out = {}
    for k, r in rules.items():
        t = first_alarm(r(LIMIT, EVERY), before + after)
        out[k] = None if t is not None and t <= 200 else (t or LONG) - 200
    return out


def real(rng, draws=200):
    """A good agent is replaced by a worse one on the same tasks. Promise: the failure rate of the first, plus 5 points."""
    groups = {}
    for name, run in outcomes().items():
        model, domain, setup = name.rsplit("_", 2)
        if setup in ("base", "default"):
            groups.setdefault(domain, {})[model] = [
                1 - int(c) for t in run["truth"] for c in t if c in "01"
            ]
    pairs = [(d, a, b) for d, g in groups.items() for a in g for b in g if a != b]
    rows = []
    for d, a, b in pairs:
        first, second = groups[d][a], groups[d][b]
        limit = min(0.95, mean(first) + 0.05)
        if mean(second) < limit + 0.05:
            continue
        for _ in range(draws):
            start = rng.sample(first, min(200, len(first)))
            t = first_alarm(E.Sentinel(limit, 500), start + rng.sample(second, len(second)))
            rows.append((d + a + b, t, len(start), mean(second) - limit))
    if not rows:
        return None
    out = {"changes": len({r[0] for r in rows}), "drawn_streams": len(rows)}
    for name, low, high in (
        ("5 to 15 points above the promise", 0.05, 0.15),
        ("more than 15 points above", 0.15, 1),
    ):
        some = [r for r in rows if low <= r[3] < high]
        if not some:
            out[name] = None  # no pair of recorded agents in this range
            continue
        delays = [t - n for _, t, n, _ in some if t and t > n]
        out[name] = {
            "alarm_before_the_change": round(mean(bool(t and t <= n) for _, t, n, _ in some), 4),
            "change_found_before_the_end": round(len(delays) / len(some), 4),
            "median_tasks_to_find_it": median(delays) if delays else None,
        }
    return out


if __name__ == "__main__":
    out = {}
    with ProcessPoolExecutor(5) as pool:
        quiet = list(pool.map(job, [("quiet", None, s) for s in range(400)], chunksize=20))
        out["mean_tasks_before_a_false_alarm_at_the_limit"] = {
            k: round(mean(r[k] for r in quiet), 1) for k in quiet[0]
        }
        found = {}
        for worse in (0.15, 0.2, 0.3, 0.5):
            got = list(pool.map(job, [("change", worse, s) for s in range(400)], chunksize=20))
            found[f"loss rate {worse:.0%}"] = {
                k: round(mean(r[k] for r in got if r[k] is not None), 1) for k in got[0]
            }
        out["mean_tasks_to_find_the_change"] = found
    save(
        "s3_sentinel",
        {
            "limit": LIMIT,
            "every": EVERY,
            "stopped_at": LONG,
            "synthetic": out,
            "real_agents": real(random.Random(SEED)),
        },
    )
