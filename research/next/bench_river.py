"""`sentinel` against the drift detectors of River (BSD-3), on real outcomes of public agents (Terminal-Bench 2.0).

A service answers like agent A, then like a weaker agent B. Every detector is tuned on some agents, on streams without
change, to sound at most once every 500 tasks on average; the others are used for the judgement. Exploratory.
Run with s4/requirements.txt: python bench_river.py
"""

import json
import random
from concurrent.futures import ProcessPoolExecutor
from statistics import mean, median

from common import HERE, engine, save
from river import drift

SEED, QUIET, LONG, AFTER, WANTED = 4042026, 60, 4000, 400, 500
S = engine("sentinel")
SETTINGS = {  # from the most to the least sensitive
    "ADWIN": (0.3, 0.1, 0.03, 0.01, 0.002, 0.0005, 1e-5),
    "Page-Hinkley": (3, 5, 8, 12, 20, 30, 50),
    "DDM": (2, 2.5, 3, 3.5, 4, 5),
}


def published(name, x):
    if name == "ADWIN":
        return drift.ADWIN(delta=x, clock=1)
    if name == "Page-Hinkley":
        return drift.PageHinkley(min_instances=20, delta=0.05, threshold=x)
    return drift.binary.DDM(warm_start=30, warning_threshold=x - 0.5, drift_threshold=x)


class Mine:
    """The limit is a promise: the usual loss of the agent plus 5 points. The others learn the usual loss alone."""

    def __init__(self, loss):
        self.guard, self.drift_detected = S.Sentinel(min(0.95, loss + 0.05), WANTED), False

    def update(self, x):
        self.drift_detected = self.guard.see(x)


def agents():
    runs = json.loads((HERE / "data/terminal-bench.json").read_text("utf-8"))["runs"]
    return {
        a: [mean(1 - y for y, _ in v) for v in by.values()] for a, by in runs.items()
    }  # loss per task


def draw(tasks, n, rng):
    return [float(rng.random() < rng.choice(tasks)) for _ in range(n)]


def quiet(job):
    make, tasks, seed = job
    rng, d = random.Random(seed), make_detector(make, mean(tasks))
    alarms = 0
    for x in draw(tasks, LONG, rng):
        d.update(x)
        if d.drift_detected:
            alarms += 1
            d = make_detector(make, mean(tasks))
    return alarms


def make_detector(make, loss):
    return Mine(loss) if make == "sentinel" else published(make[0], SETTINGS[make[0]][make[1]])


def change(job):
    make, before, after, seed = job
    rng, d = random.Random(seed), make_detector(make, mean(before))
    for x in draw(before, 300, rng):
        d.update(x)
        if d.drift_detected:  # a false alarm before the change: start again
            d = make_detector(make, mean(before))
    for t, x in enumerate(draw(after, AFTER, rng), 1):
        d.update(x)
        if d.drift_detected:
            return t
    return None


def main():
    table, rng = agents(), random.Random(SEED)
    names = rng.sample(sorted(table), len(table))
    tune, judge = names[:40], names[40:]
    pairs = {}
    for a in judge:
        for b in judge:
            drop = mean(table[b]) - mean(table[a])
            for low, high in ((0.1, 0.2), (0.2, 0.35)):
                if low <= drop < high:
                    pairs.setdefault(f"loses {low:.0%} to {high:.0%}", []).append((a, b))
    out = {}
    with ProcessPoolExecutor(5) as pool:
        chosen = {"sentinel": "sentinel"}
        for name, options in SETTINGS.items():
            for k in range(len(options)):
                got = list(
                    pool.map(
                        quiet, [((name, k), table[a], f"{SEED}{a}") for a in tune[:20]], chunksize=2
                    )
                )
                if sum(got) * WANTED <= LONG * len(got):
                    break
            chosen[name] = (name, k)
        for name, make in chosen.items():
            false = list(
                pool.map(quiet, [(make, table[a], f"{SEED}judge{a}") for a in judge], chunksize=4)
            )
            row = {
                "tasks_between_false_alarms": round(LONG * len(false) / max(1, sum(false))),
                "setting": 0 if name == "sentinel" else make[1],
            }
            for label, some in pairs.items():
                some = random.Random(f"{SEED}{label}").sample(some, min(300, len(some)))
                got = list(
                    pool.map(
                        change,
                        [(make, table[a], table[b], f"{SEED}{a}{b}") for a, b in some],
                        chunksize=10,
                    )
                )
                row[label] = {
                    "found": round(mean(g is not None for g in got), 4),
                    "median_delay": median(g or AFTER for g in got),
                }
            out[name] = row
    save("s4_river", {"data": "real", "source": "Terminal-Bench 2.0 outcomes, detectors of River 0.27", "wanted_between_false_alarms": WANTED,
                      "agents_judged": len(judge), "detectors": out, "note": "outcomes drawn from the measured success of each agent on each task"})  # fmt: skip


if __name__ == "__main__":
    main()
