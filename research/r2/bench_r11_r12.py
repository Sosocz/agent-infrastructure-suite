"""R11 / R12 benchmark at EQUAL GUARANTEES. Synthetic data only: no result here generalizes by itself.

R11: every strategy returns the exact verdict (stop only when lower >= required or upper < required).
     They differ only in inspection cost. Exact expectations for n <= 6, paired Monte Carlo above.
R12: local, full and hybrid updates must give the same projection as full recomputation (checked
     after every update, outside the timed region). They differ only in time.
    .venv/Scripts/python research/r2/bench_r11_r12.py
"""

import json
import platform
import random
import statistics
import sys
import time
from fractions import Fraction as F
from itertools import permutations, product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.engines.adaptive import adaptive_policy, next_inspection, policy_cost
from backend.engines.trust import CheckGraph, hybrid_budget

SEED = 20261215


def quantiles(xs):
    xs = sorted(xs)
    pick = lambda q: xs[min(len(xs) - 1, int(q * len(xs)))]
    return {
        "min": xs[0],
        "median": statistics.median(xs),
        "p90": pick(0.9),
        "max": xs[-1],
        "n": len(xs),
    }


def best_fixed(w, c, p, t):
    items = list(w)
    worlds = list(product((False, True), repeat=len(items)))

    def expected(order):
        total = F(0)
        for world in worlds:
            fact = dict(zip(items, world, strict=True))
            mass = F(1)
            for i in items:
                mass *= p[i] if fact[i] else 1 - p[i]
            lo, hi, spent = 0, sum(w.values()), 0
            for i in order:
                if lo >= t or hi < t:
                    break
                spent += c[i]
                lo, hi = (lo + w[i], hi) if fact[i] else (lo, hi - w[i])
            total += mass * spent
        return total

    return min(expected(o) for o in permutations(items))


def static_order(w, c, p, t):
    """Non-adaptive baseline: fixed order by c/p (the order a static plan assuming success would use)."""
    order = sorted(w, key=lambda i: (c[i] / p[i], i))
    return lambda state: next(i for i in order if i not in state)


def draw(rng, n, profile):
    items = [f"i{k}" for k in range(n)]
    w = dict.fromkeys(items, 1)
    c = {i: rng.choice([1, 2, 3, 5, 13]) for i in items}
    if profile == "uniform_p":
        p = {i: F(rng.randrange(1, 20), 20) for i in items}
        t = rng.randrange(1, n + 1)
    else:  # "high_pass": most evidence is present, target 90 % coverage
        p = {i: F(rng.randrange(85, 100), 100) for i in items}
        t = -(-9 * n // 10)
    return w, c, p, t


def r11_exact():
    rng = random.Random(SEED)
    out = {}
    for profile in ("uniform_p", "high_pass"):
        vs_fixed, vs_static, strict = [], [], 0
        for _ in range(150):
            w, c, p, t = draw(rng, rng.randrange(2, 7), profile)
            opt = policy_cost(w, c, p, t, adaptive_policy(w, c, p, t))
            fixed = best_fixed(w, c, p, t)
            stat = policy_cost(w, c, p, t, static_order(w, c, p, t))
            assert opt <= fixed <= stat or opt <= fixed
            vs_fixed.append(float((fixed - opt) / fixed) * 100 if fixed else 0.0)
            vs_static.append(float((stat - opt) / stat) * 100 if stat else 0.0)
            strict += opt < fixed
        out[profile] = {
            "saving_vs_best_fixed_order_percent": quantiles(vs_fixed),
            "saving_vs_static_c_over_p_order_percent": quantiles(vs_static),
            "strictly_better_than_best_fixed": strict,
        }
    return out


def simulate(policy, w, c, t, world):
    state, spent = {}, 0
    while True:
        lo = sum(w[i] for i in state if state[i])
        hi = sum(w.values()) - sum(w[i] for i in state if not state[i])
        if lo >= t or hi < t:
            return spent
        i = policy(state)
        state[i] = world[i]
        spent += c[i]


def r11_large():
    """Paired Monte Carlo (same worlds for both strategies). k-of-n rule vs static c/p order."""
    rng = random.Random(SEED + 1)
    out = {}
    for n in (20, 100):
        for profile in ("uniform_p", "high_pass"):
            rel = []
            for _ in range(10):
                w, c, p, t = draw(rng, n, profile)
                adaptive = adaptive_policy(w, c, p, t)
                stat = static_order(w, c, p, t)
                diffs, base = [], []
                for _ in range(200):
                    world = {i: rng.random() < p[i] for i in w}
                    a, s = simulate(adaptive, w, c, t, world), simulate(stat, w, c, t, world)
                    diffs.append(s - a)
                    base.append(s)
                rel.append(100 * statistics.mean(diffs) / statistics.mean(base))
            out[f"n{n}_{profile}"] = quantiles(rel)
    return out


def r11_scale():
    rows = {}
    for n in (10, 100, 1_000, 10_000):
        w = {f"i{k}": 1 for k in range(n)}
        rng = random.Random(n)
        c = {i: rng.choice([1, 2, 3]) for i in w}
        p = {i: F(rng.randrange(1, 20), 20) for i in w}
        started = time.perf_counter()
        next_inspection(w, c, p, n // 2)
        rows[f"k_of_n_n{n}_ms"] = round(1000 * (time.perf_counter() - started), 3)
    for n in (6, 8, 10, 12):
        rng = random.Random(n)
        w = {f"i{k}": rng.choice([1, 2, 3, 7]) for k in range(n)}
        c = {i: rng.choice([1, 2, 3]) for i in w}
        p = {i: F(rng.randrange(1, 20), 20) for i in w}
        started = time.perf_counter()
        step = next_inspection(w, c, p, sum(w.values()) // 2, max_states=2_000_000)
        rows[f"dp_weighted_n{n}"] = {
            "ms": round(1000 * (time.perf_counter() - started), 1),
            "states": step["states"],
            "method": step["method"],
        }
    return rows


def r11_miscalibration():
    """Plan with wrong probabilities, pay with the true ones. Same exact verdicts."""
    rng = random.Random(SEED + 2)
    regret_adaptive, regret_fixed, worse = [], [], 0
    for _ in range(120):
        w, c, true_p, t = draw(rng, rng.randrange(2, 6), "uniform_p")
        believed = {
            i: min(F(19, 20), max(F(1, 20), true_p[i] + F(rng.randrange(-6, 7), 20))) for i in w
        }
        opt = policy_cost(w, c, true_p, t, adaptive_policy(w, c, true_p, t))
        planned = policy_cost(w, c, true_p, t, adaptive_policy(w, c, believed, t))
        stat = policy_cost(w, c, true_p, t, static_order(w, c, believed, t))
        regret_adaptive.append(float((planned - opt) / opt) * 100 if opt else 0.0)
        regret_fixed.append(float((stat - opt) / opt) * 100 if opt else 0.0)
        worse += planned > stat
    return {
        "regret_adaptive_planned_with_wrong_p_percent": quantiles(regret_adaptive),
        "regret_static_order_with_wrong_p_percent": quantiles(regret_fixed),
        "adaptive_worse_than_static": worse,
        "cases": 120,
    }


def graph(kind, n, rng):
    if kind == "chain":
        return {f"t{k}": [f"t{k - 1}"] if k else [] for k in range(n)}
    if kind == "tree":
        return {f"t{k}": [f"t{(k - 1) // 2}"] if k else [] for k in range(n)}
    if kind == "fan_in":  # many independent roots feeding a few sinks
        roots = n - 10
        g = {f"t{k}": [] for k in range(roots)}
        for k in range(roots, n):
            g[f"t{k}"] = [f"t{j}" for j in rng.sample(range(roots), 200)]
        return g
    g = {}  # dense: up to 6 parents among the 50 previous nodes
    for k in range(n):
        g[f"t{k}"] = [f"t{j}" for j in rng.sample(range(max(0, k - 50), k), min(k, 6))]
    return g


def calibrate(n=10_000):
    g = graph("chain", n, random.Random(0))
    view = CheckGraph(g, dict.fromkeys(g, True))
    started = time.perf_counter()
    for _ in range(5):
        view.full()
    full_per_node = (time.perf_counter() - started) / (5 * n)
    started = time.perf_counter()
    evals = 0
    for value in (False, True, False, True, False):
        evals += view.update_hybrid({"t0": value}, 10**9)["evaluations"]
    local_per_eval = (time.perf_counter() - started) / evals
    return full_per_node / local_per_eval


def r12(ratio):
    out = {}
    for kind, n in (("chain", 10_000), ("tree", 10_000), ("fan_in", 10_000), ("dense", 5_000)):
        for rate in (0.001, 0.01, 0.1):
            ratios, times, mismatches, fallbacks = [], {"full": [], "local": [], "hybrid": []}, 0, 0
            for seed in range(3):
                rng = random.Random(SEED + seed)
                g = graph(kind, n, rng)
                facts = {t: rng.random() < 0.97 for t in g}
                views = {m: CheckGraph(g, facts) for m in ("local", "hybrid")}
                budget = hybrid_budget(n, ratio)
                for _ in range(10):
                    changes = {
                        t: rng.random() < 0.5 for t in rng.sample(list(g), max(1, int(rate * n)))
                    }
                    started = time.perf_counter()
                    views["local"].update(changes)
                    t_local = time.perf_counter() - started
                    started = time.perf_counter()
                    result = views["hybrid"].update_hybrid(changes, budget)
                    t_hybrid = time.perf_counter() - started
                    started = time.perf_counter()
                    reference = views["local"].full()
                    t_full = time.perf_counter() - started
                    mismatches += views["local"].snapshot() != reference
                    mismatches += views["hybrid"].snapshot() != reference
                    fallbacks += result["mode"] == "full"
                    times["full"].append(t_full)
                    times["local"].append(t_local)
                    times["hybrid"].append(t_hybrid)
                    ratios.append(t_hybrid / min(t_local, t_full))
            out[f"{kind}_n{n}_changes{rate:g}"] = {
                "median_ms": {m: round(1000 * statistics.median(v), 3) for m, v in times.items()},
                "hybrid_over_best_of_local_and_full": {
                    "median": round(statistics.median(ratios), 3),
                    "max": round(max(ratios), 3),
                },
                "fallbacks": fallbacks,
                "updates": len(ratios),
                "mismatches_vs_full": mismatches,
            }
    return out


def r12_worst_case(ratio, n=10_000):
    """Every update flips the root of a chain: local propagation touches all n nodes."""
    g = graph("chain", n, random.Random(0))
    views = {m: CheckGraph(g, dict.fromkeys(g, True)) for m in ("local", "hybrid")}
    budget = hybrid_budget(n, ratio)
    times, ratios, mismatches, fallbacks = {"full": [], "local": [], "hybrid": []}, [], 0, 0
    for step in range(30):
        changes = {"t0": step % 2 == 1}
        started = time.perf_counter()
        views["local"].update(changes)
        t_local = time.perf_counter() - started
        started = time.perf_counter()
        result = views["hybrid"].update_hybrid(changes, budget)
        t_hybrid = time.perf_counter() - started
        started = time.perf_counter()
        reference = views["local"].full()
        t_full = time.perf_counter() - started
        mismatches += (views["local"].snapshot() != reference) + (
            views["hybrid"].snapshot() != reference
        )
        fallbacks += result["mode"] == "full"
        for m, v in (("full", t_full), ("local", t_local), ("hybrid", t_hybrid)):
            times[m].append(v)
        ratios.append(t_hybrid / min(t_local, t_full))
    return {
        "median_ms": {m: round(1000 * statistics.median(v), 3) for m, v in times.items()},
        "hybrid_over_best_of_local_and_full": {
            "median": round(statistics.median(ratios), 3),
            "max": round(max(ratios), 3),
        },
        "fallbacks": fallbacks,
        "updates": len(ratios),
        "mismatches_vs_full": mismatches,
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ratio = calibrate()
    results = {
        "seed": SEED,
        "machine": {"python": platform.python_version(), "processor": platform.processor()},
        "r11_exact_small": r11_exact(),
        "r11_paired_monte_carlo": r11_large(),
        "r11_scale": r11_scale(),
        "r11_miscalibration": r11_miscalibration(),
        "r12_calibrated_full_over_local_ratio": round(ratio, 3),
        "r12": r12(ratio),
        "r12_worst_case_chain_root_flip": r12_worst_case(ratio),
    }
    path = Path(__file__).with_name("bench_r11_r12.json")
    path.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
