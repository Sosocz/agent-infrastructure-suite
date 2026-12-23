"""Local deterministic checks and small, separately timed sensitivity experiments."""

import json
import platform
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns

from backend.engines.failures import anytime_hoeffding, wilson
from backend.engines.trust import CheckGraph
from tests.test_r1_extensions import check_streams, check_updates
from tests.test_r1_oracles import check_bounds, check_graphs, check_plans


def summary(ns):
    ms = sorted(t / 1_000_000 for t in ns)
    return {"p50_ms": median(ms), "p95_ms": ms[19], "p99_ms": ms[20]}


def benchmark():
    rng = Random(6203)
    for n in (100, 1000, 10000):
        for shape in ("chain", "tree"):
            dag = {
                i: [] if i == 0 else [i - 1 if shape == "chain" else (i - 1) // 2] for i in range(n)
            }
            for pct in (0, 1, 10, 100):
                initial = dict.fromkeys(dag, True)
                start = perf_counter_ns()
                view = CheckGraph(dag, initial)
                build = perf_counter_ns() - start
                changed = rng.sample(range(n), n * pct // 100)
                local, full, visited = [], [], []
                for k in range(24):
                    delta = dict.fromkeys(changed, None if k % 2 == 0 else True)
                    start = perf_counter_ns()
                    recomputed = view.update(delta)
                    midpoint = perf_counter_ns()
                    expected = view.full()
                    end = perf_counter_ns()
                    if view.snapshot() != expected:
                        raise AssertionError((n, shape, pct, k))
                    if k >= 3:
                        visited.append(recomputed)
                        local.append(midpoint - start)
                        full.append(end - midpoint)
                yield {
                    "n": n,
                    "shape": shape,
                    "changed_percent": pct,
                    "median_recomputed": median(visited),
                    "build_ms": build / 1_000_000,
                    "local": summary(local),
                    "full": summary(full),
                }


def simulate():
    rng = Random(9041)
    runs = 1000
    intervals = [[anytime_hoeffding(k, n) for k in range(n + 1)] for n in range(1, 201)]
    for p in (0.01, 0.1, 0.5):
        misses = 0
        for _ in range(runs):
            failed = 0
            outside = False
            for row in intervals:
                failed += rng.random() < p
                low, high = row[failed]
                outside |= not low <= p <= high
            misses += outside
        yield {
            "p": p,
            "n_max": 200,
            "trajectories": runs,
            "any_prefix_misses": misses,
            "wilson_95_for_miss_rate": wilson(misses, runs),
        }


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "machine": platform.machine(),
                "hashes": {
                    str(path.as_posix()): sha256(path.read_bytes()).hexdigest()
                    for path in [
                        *sorted(Path("backend/engines").glob("*.py")),
                        Path("research/r1/verify.py"),
                    ]
                },
                "oracles": {
                    "bounds": check_bounds(),
                    "inspection": check_plans(),
                    "closure": check_graphs(),
                    "proofs": check_streams(),
                    "updates": check_updates(),
                },
                "bernoulli_seed": 9041,
                "simulation": list(simulate()),
                "bench_seed": 6203,
                "warmups": 3,
                "repeats": 21,
                "revalidation": list(benchmark()),
            },
            indent=2,
        )
    )
