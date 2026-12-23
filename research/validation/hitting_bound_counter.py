"""Independent check of R-V6-03 (hitting-set upper bound for disjoint recorded origins).

Claim: if H meets every eligible origin set, any family of proofs with pairwise disjoint origin sets has
at most |H| members (map each proof to one of its origins in H; disjointness makes the map injective).
This is weak LP duality between set packing and hitting set; it is not new.

Run: python -m research.validation.hitting_bound_counter
Families differ from ChatGPT's script: DAG-derived provenance, near-disjoint sets, hub-heavy sets and the
API limits (512 proofs, 16384 incidences) for CPU. The optimum comes from an exact search with
branch and bound written here, not from a mask DP.
"""

import json
import time
from random import Random

from backend.engines.independence import disjoint


def greedy_hitting(sets):
    pending = {k: frozenset(v) for k, v in sets.items()}
    hits = []
    while pending:
        counts = {}
        for origins in pending.values():
            for o in origins:
                counts[o] = counts.get(o, 0) + 1
        best = min(counts, key=lambda o: (-counts[o], o))
        hits.append(best)
        pending = {k: v for k, v in pending.items() if best not in v}
    return hits


def exact_packing(sets):
    items = sorted(sets.values(), key=len)
    best = 0

    def search(i, used, count):
        nonlocal best
        if count + (len(items) - i) <= best:
            return
        if i == len(items):
            best = max(best, count)
            return
        if used.isdisjoint(items[i]):
            search(i + 1, used | items[i], count + 1)
        search(i + 1, used, count)

    search(0, frozenset(), 0)
    return best


def family(rng, kind):
    n = rng.randint(17, 30)
    labels = [f"o{i}" for i in range(rng.randint(6, 14))]
    if kind == "hub":
        hubs = labels[:2]
        return {
            f"e{i}": {rng.choice(hubs)} | set(rng.sample(labels, rng.randint(0, 2)))
            for i in range(n)
        }
    if kind == "near_disjoint":
        return {f"e{i}": set(rng.sample(labels, rng.randint(1, 2))) for i in range(n)}
    # "chain": provenance through shared intermediate builds (prefix unions)
    out = {}
    for i in range(n):
        start = rng.randrange(len(labels))
        out[f"e{i}"] = set(labels[start : start + rng.randint(1, 4)])
    return out


def check(kind, cases, seed):
    rng = Random(seed)
    stats = {"cases": cases, "wrong": 0, "improved": 0, "old_gap": 0, "new_gap": 0, "closed": 0}
    for _ in range(cases):
        sets = family(rng, kind)
        old = disjoint({k: frozenset(v) for k, v in sets.items()})
        h = greedy_hitting(sets)
        opt = exact_packing({k: frozenset(v) for k, v in sets.items()})
        upper = min(old["upper"], len(h))
        stats["wrong"] += not (old["lower"] <= opt <= upper)
        stats["improved"] += upper < old["upper"]
        stats["old_gap"] += old["upper"] - opt
        stats["new_gap"] += upper - opt
        stats["closed"] += upper == old["lower"]
    return stats


def limit_cost(seed):
    rng = Random(seed)
    labels = [f"o{i}" for i in range(256)]
    sets = {f"e{i}": set(rng.sample(labels, 32)) for i in range(512)}  # 16384 incidences
    start = time.perf_counter()
    h = greedy_hitting(sets)
    return {
        "proofs": 512,
        "incidences": 16384,
        "hitting_set": len(h),
        "seconds": round(time.perf_counter() - start, 4),
    }


if __name__ == "__main__":
    report = {
        k: check(k, 400, seed) for seed, k in enumerate(["hub", "near_disjoint", "chain"], 61)
    }
    report["api_limit_cpu"] = limit_cost(7)
    print(json.dumps(report, indent=2))
