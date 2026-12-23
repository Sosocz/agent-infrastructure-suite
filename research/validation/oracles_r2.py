"""Independent checks of the R2 proposals (R11 adaptive inspection, R12 hybrid recompute,
R13 DSSE/Ed25519 feasibility, R14 time-uniform bounds). Agent: claude.

Nothing from the R2 archive is imported or executed here. Different seed, different
instance distribution, different methods:
  - R11: explicit enumeration of every adaptive decision tree (no Bellman principle),
    Monte-Carlo replay of the optimal policy, the k-of-n rule of Salloum-Breuer / Ben-Dov
    (two orderings c/p and c/(1-p), reconstructed: labelled as such), and robustness of
    the plan when the planning probabilities are wrong.
  - R12: a budgeted hybrid (local propagation, fall back to a full pass) measured in node
    evaluations, which is machine independent, plus the rollback counterexample.
  - R14: widths and Monte-Carlo validity of three time-uniform intervals.
Run from the repository root: .venv/Scripts/python research/validation/oracles_r2.py
"""

import base64
import json
import math
import random
import sys
import time
from fractions import Fraction as F
from functools import lru_cache
from itertools import permutations
from pathlib import Path

SEED = 1512_2026
OUT: dict = {}

# ------------------------------------------------------------------ R11 helpers


def determined(weights, state, t):
    lo = sum(w for w, s in zip(weights, state, strict=True) if s == 1)
    hi = lo + sum(w for w, s in zip(weights, state, strict=True) if s is None)
    return "pass" if lo >= t else "fail" if hi < t else None


def child(state, i, outcome):
    return state[:i] + (outcome,) + state[i + 1 :]


def bellman(weights, costs, probs, t):
    @lru_cache(None)
    def v(state):
        if determined(weights, state, t):
            return F(0), None
        return min(
            (
                costs[i]
                + probs[i] * v(child(state, i, 1))[0]
                + (1 - probs[i]) * v(child(state, i, 0))[0],
                i,
            )
            for i, s in enumerate(state)
            if s is None
        )

    return v


def all_trees(weights, costs, probs, t):
    """Expected cost of EVERY adaptive policy, enumerated explicitly (n <= 4)."""

    @lru_cache(None)
    def costs_of(state):
        if determined(weights, state, t):
            return (F(0),)
        out = []
        for i, s in enumerate(state):
            if s is None:
                for a in costs_of(child(state, i, 1)):
                    for b in costs_of(child(state, i, 0)):
                        out.append(costs[i] + probs[i] * a + (1 - probs[i]) * b)
        return tuple(out)

    return costs_of((None,) * len(weights))


def evaluate(policy, weights, costs, probs, t, state=None):
    state = (None,) * len(weights) if state is None else state
    if determined(weights, state, t):
        return F(0)
    i = policy(state)
    return (
        costs[i]
        + probs[i] * evaluate(policy, weights, costs, probs, t, child(state, i, 1))
        + (1 - probs[i]) * evaluate(policy, weights, costs, probs, t, child(state, i, 0))
    )


def best_fixed(weights, costs, probs, t):
    best = None
    for order in permutations(range(len(weights))):

        def policy(state, order=order):
            return next(i for i in order if state[i] is None)

        value = evaluate(policy, weights, costs, probs, t)
        best = value if best is None else min(best, value)
    return best


def kofn_rule(costs, probs, t):
    """Unit weights. Reconstructed Salloum-Breuer / Ben-Dov strategy: test an item that is
    among the first `a` remaining by c/p and among the first `b` remaining by c/(1-p),
    a = successes still needed, b = failures still needed to decide `fail`."""
    n = len(costs)
    by_success = sorted(range(n), key=lambda i: (costs[i] / probs[i], i))
    by_failure = sorted(range(n), key=lambda i: (costs[i] / (1 - probs[i]), i))

    def policy(state):
        a = t - sum(1 for s in state if s == 1)
        b = (n - t + 1) - sum(1 for s in state if s == 0)
        first = [i for i in by_success if state[i] is None][:a]
        second = set([i for i in by_failure if state[i] is None][:b])
        return next(i for i in first if i in second)

    return policy


def instance(rng, n, unit=False):
    weights = tuple(1 if unit else rng.choice([1, 1, 2, 3, 7]) for _ in range(n))
    costs = tuple(rng.choice([1, 2, 3, 5, 13]) for _ in range(n))
    probs = tuple(F(rng.randrange(1, 20), 20) for _ in range(n))
    t = rng.randrange(1, sum(weights) + 1)
    return weights, costs, probs, t


def check_r11():
    rng = random.Random(SEED + 1)
    bad, trees, strict, rel_gain = [], 0, 0, []
    for _ in range(400):
        n = rng.randrange(1, 5)
        w, c, p, t = instance(rng, n)
        v = bellman(w, c, p, t)
        opt = v((None,) * n)[0]
        every = all_trees(w, c, p, t)
        trees += len(every)
        if min(every) != opt:
            bad.append({"trees": (w, c, [str(x) for x in p], t)})
        fixed = best_fixed(w, c, p, t)
        if opt > fixed:
            bad.append({"adaptive_worse": (w, c, t)})
        strict += opt < fixed
        rel_gain.append(float((fixed - opt) / fixed) if fixed else 0.0)
    # Unit weights: the polynomial k-of-n rule against the exponential DP, n up to 9.
    kofn_bad, kofn_cases = [], 0
    for _ in range(300):
        n = rng.randrange(1, 8)
        w, c, p, t = instance(rng, n, unit=True)
        opt = bellman(w, c, p, t)((None,) * n)[0]
        rule = evaluate(kofn_rule(c, p, t), w, c, p, t)
        kofn_cases += 1
        if rule != opt:
            kofn_bad.append(
                {
                    "costs": c,
                    "probs": [str(x) for x in p],
                    "t": t,
                    "rule": str(rule),
                    "dp": str(opt),
                }
            )
    # Monte-Carlo replay of the optimal policy: verdict always right, mean cost ~ V.
    mc_wrong, gaps = 0, []
    for _ in range(60):
        n = rng.randrange(2, 7)
        w, c, p, t = instance(rng, n)
        v = bellman(w, c, p, t)
        total = 0
        for _ in range(2000):
            world = [rng.random() < float(x) for x in p]
            state, spent = (None,) * n, 0
            while not determined(w, state, t):
                i = v(state)[1]
                spent += c[i]
                state = child(state, i, 1 if world[i] else 0)
            truth = "pass" if sum(wi for wi, x in zip(w, world, strict=True) if x) >= t else "fail"
            mc_wrong += determined(w, state, t) != truth
            total += spent
        gaps.append(
            abs(total / 2000 - float(v((None,) * n)[0])) / max(1.0, float(v((None,) * n)[0]))
        )
    # Wrong planning probabilities: the verdict stays certain, only the cost moves.
    regret_adaptive, regret_fixed, worse_than_fixed, robust = [], [], 0, 0
    for _ in range(200):
        n = rng.randrange(2, 6)
        w, c, true_p, t = instance(rng, n)
        noisy = tuple(
            min(F(19, 20), max(F(1, 20), q + F(rng.choice([-6, -3, 3, 6]), 20))) for q in true_p
        )
        plan = bellman(w, c, noisy, t)
        adaptive = evaluate(lambda s, plan=plan: plan(s)[1], w, c, true_p, t)
        opt = bellman(w, c, true_p, t)((None,) * n)[0]
        best_order, best_val = None, None
        for order in permutations(range(n)):

            def pol(s, order=order):
                return next(i for i in order if s[i] is None)

            val = evaluate(pol, w, c, noisy, t)
            if best_val is None or val < best_val:
                best_order, best_val = order, val
        fixed = evaluate(
            lambda s, order=best_order: next(i for i in order if s[i] is None), w, c, true_p, t
        )
        regret_adaptive.append(float((adaptive - opt) / opt) if opt else 0.0)
        regret_fixed.append(float((fixed - opt) / opt) if opt else 0.0)
        worse_than_fixed += adaptive > fixed
        robust += 1
    # Scale of the exact DP.
    scale = {}
    for n in (6, 8, 10):
        w, c, p, t = instance(rng, n)
        t0 = time.perf_counter()
        v = bellman(w, c, p, t)
        v((None,) * n)
        scale[n] = {
            "seconds": round(time.perf_counter() - t0, 2),
            "states": v.cache_info().currsize,
        }
    OUT["R11"] = {
        "instances_vs_all_trees": 400,
        "policies_enumerated": trees,
        "disagreements": len(bad),
        "examples": bad[:3],
        "strict_gain_vs_best_fixed": strict,
        "mean_gain_vs_best_fixed": round(sum(rel_gain) / len(rel_gain), 4),
        "max_gain_vs_best_fixed": round(max(rel_gain), 4),
        "kofn_rule_vs_dp": {
            "cases": kofn_cases,
            "disagreements": len(kofn_bad),
            "examples": kofn_bad[:3],
        },
        "monte_carlo": {
            "instances": 60,
            "replays": 120000,
            "wrong_verdicts": mc_wrong,
            "max_relative_gap_mean_cost": round(max(gaps), 4),
        },
        "miscalibrated_probs": {
            "instances": robust,
            "noise": "+-0.15 or +-0.30, clipped to [0.05, 0.95]",
            "mean_regret_adaptive": round(sum(regret_adaptive) / robust, 4),
            "max_regret_adaptive": round(max(regret_adaptive), 4),
            "mean_regret_best_fixed": round(sum(regret_fixed) / robust, 4),
            "adaptive_worse_than_fixed": worse_than_fixed,
        },
        "dp_scale": scale,
    }


# ------------------------------------------------------------------ R12 hybrid


def shapes(rng, n):
    yield "chain", {i: ([i - 1] if i else []) for i in range(n)}
    yield "tree", {i: ([(i - 1) // 2] if i else []) for i in range(n)}
    yield "fan_in", {i: ([] if i < n - 1 else list(range(n - 1))) for i in range(n)}
    yield (
        "dense",
        {i: [j for j in range(max(0, i - 30), i) if rng.random() < 0.2] for i in range(n)},
    )


def full_eval(graph, local):
    values = {}
    for v in sorted(graph):  # labels are a topological order by construction
        vals = [local[v]] + [values[p] for p in graph[v]]
        values[v] = False if False in vals else None if None in vals else True
    return values


def local_update(graph, children, values, local, changed, budget):
    """Topological propagation with early cutoff. Returns (evaluations, aborted)."""
    import heapq

    heap, queued, evals = sorted(changed), set(changed), 0
    heapq.heapify(heap)
    while heap:
        v = heapq.heappop(heap)
        evals += 1
        if evals > budget:
            return evals, True
        vals = [local[v]] + [values[p] for p in graph[v]]
        new = False if False in vals else None if None in vals else True
        if new is values[v]:
            continue
        values[v] = new
        for c in children[v]:
            if c not in queued:
                queued.add(c)
                heapq.heappush(heap, c)
    return evals, False


def check_r12():
    rng = random.Random(SEED + 2)
    n, rows, mismatches, rollback_bad = 4000, [], 0, 0
    for name, graph in shapes(rng, n):
        children = {v: [] for v in graph}
        for v, ps in graph.items():
            for p in ps:
                children[p].append(v)
        for pct in (0.1, 1, 10):
            for budget_factor in (0.25, 1.0):
                budget = int(budget_factor * n)
                local = dict.fromkeys(graph, True)
                values = full_eval(graph, local)
                costs = {"local": 0, "full": 0, "hybrid": 0, "hindsight": 0}
                worst = 0.0
                for step in range(12):
                    changed = rng.sample(range(n), max(1, int(n * pct / 100)))
                    for v in changed:
                        local[v] = None if step % 2 == 0 else True
                    trial = dict(values)
                    evals, _ = local_update(graph, children, trial, local, changed, 10**9)
                    hybrid_values = dict(values)
                    h_evals, h_aborted = local_update(
                        graph, children, hybrid_values, local, changed, budget
                    )
                    if h_aborted:
                        hybrid_values = full_eval(graph, local)  # discard the partial state
                        h_evals = budget + n
                    reference = full_eval(graph, local)
                    if hybrid_values != reference or trial != reference:
                        mismatches += 1
                    costs["local"] += evals
                    costs["full"] += n
                    costs["hybrid"] += h_evals
                    costs["hindsight"] += min(evals, n)
                    worst = max(worst, h_evals / min(evals, n))
                    values = reference
                rows.append(
                    {
                        "graph": name,
                        "changed_percent": pct,
                        "budget": f"{budget_factor}n",
                        **costs,
                        "worst_step_ratio_vs_hindsight": round(worst, 3),
                    }
                )
    # Counterexample: abort without discarding the partial state, then keep updating.
    graph = {i: ([i - 1] if i else []) for i in range(50)}
    children = {i: ([i + 1] if i < 49 else []) for i in range(50)}
    local = dict.fromkeys(graph, True)
    values = full_eval(graph, local)
    local[0] = False
    local_update(graph, children, values, local, [0], 10)  # aborted at 10 evaluations, kept
    local[49] = True
    local_update(graph, children, values, local, [49], 10**9)
    rollback_bad = int(values != full_eval(graph, local))
    OUT["R12"] = {
        "nodes": n,
        "metric": "node evaluations",
        "rows": rows,
        "hybrid_vs_full_mismatches": mismatches,
        "partial_state_kept_gives_wrong_result": bool(rollback_bad),
    }


# ------------------------------------------------------------------ R13 feasibility


def check_r13():
    def pae(payload_type: bytes, body: bytes) -> bytes:
        return b"DSSEv1 %d %s %d %s" % (len(payload_type), payload_type, len(body), body)

    vector = pae(b"http://example.com/HelloWorld", b"hello world")
    result = {
        "pae_test_vector": vector == b"DSSEv1 29 http://example.com/HelloWorld 11 hello world"
    }
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        key = Ed25519PrivateKey.generate()
        body = json.dumps(
            {"verdict": "accept", "lower": {"num": "9", "den": "10"}},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        kind = b"application/vnd.ais.certificate+json"
        sig = key.sign(pae(kind, body))
        envelope = {
            "payloadType": kind.decode(),
            "payload": base64.b64encode(body).decode(),
            "signatures": [{"keyid": "k1", "sig": base64.b64encode(sig).decode()}],
        }
        pub = key.public_key()
        pub.verify(sig, pae(kind, base64.b64decode(envelope["payload"])))
        tampered = []
        for kind2, body2 in (
            (kind, body.replace(b"accept", b"reject")),
            (b"application/vnd.other+json", body),
        ):
            try:
                pub.verify(sig, pae(kind2, body2))
                tampered.append("accepted")
            except InvalidSignature:
                tampered.append("refused")
        result.update(ed25519_signature_bytes=len(sig), roundtrip=True, tamper_controls=tampered)
    except ImportError:
        result["cryptography"] = "absent"
    OUT["R13"] = result


# ------------------------------------------------------------------ R14 bounds


def binom_cdf(k, n, p):
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if k >= n else 0.0
    lp, lq = math.log(p), math.log1p(-p)
    terms = [
        math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq
        for i in range(k + 1)
    ]
    top = max(terms)
    return min(1.0, math.exp(top) * sum(math.exp(x - top) for x in terms))


def cp_union(k, n, alpha=0.05):
    a = 6 * alpha / (math.pi**2 * n * n)

    def solve(f):
        lo, hi = 0.0, 1.0
        for _ in range(70):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if f(mid) > a / 2 else (lo, mid)
        return (lo + hi) / 2

    upper = 1.0 if k == n else solve(lambda q: binom_cdf(k, n, q))
    lower = 0.0 if k == 0 else 1 - solve(lambda q: binom_cdf(n - k, n, q))
    return lower, upper


def hoeffding_union(k, n, alpha=0.05):
    r = math.sqrt((2 * math.log(n) + math.log(math.pi**2 / 3) - math.log(alpha)) / (2 * n))
    return max(0.0, k / n - r), min(1.0, k / n + r)


def howard(k, n, alpha=0.05):
    """Howard et al. eq. (11), 1-sub-Gaussian, one-sided at alpha/2 per side, scaled by
    sigma = 1/2 (Bernoulli). 5.2 / (alpha/2) = 10.4 / alpha, as in their eq. (2)."""
    r = 0.5 * 1.7 * math.sqrt((math.log(math.log(2 * n)) + 0.72 * math.log(10.4 / alpha)) / n)
    return max(0.0, k / n - r), min(1.0, k / n + r)


def check_r14():
    widths = {}
    for n in (100, 1000, 10_000, 100_000):
        for frac in (0.0, 0.05, 0.5):
            k = int(n * frac)
            row = {}
            for name, fn in (
                ("hoeffding_union", hoeffding_union),
                ("clopper_pearson_union", cp_union),
                ("howard_stitched", howard),
            ):
                lo, hi = fn(k, n)
                row[name] = [round(lo, 5), round(hi, 5), round(hi - lo, 5)]
            widths[f"{k}/{n}"] = row
    rng = random.Random(SEED + 4)
    horizon, runs, escape = 2000, 400, {}
    rad = [None] + [
        0.5 * 1.7 * math.sqrt((math.log(math.log(2 * n)) + 0.72 * math.log(10.4 / 0.05)) / n)
        for n in range(1, horizon + 1)
    ]
    for p in (0.05, 0.5):
        out = 0
        for _ in range(runs):
            k = 0
            for n in range(1, horizon + 1):
                k += rng.random() < p
                if abs(k / n - p) > rad[n]:
                    out += 1
                    break
        escape[str(p)] = out / runs
    OUT["R14"] = {
        "alpha": 0.05,
        "widths_lo_hi_width": widths,
        "howard_simultaneous_miscoverage": {"horizon": horizon, "runs": runs, **escape},
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    for fn in (check_r11, check_r12, check_r13, check_r14):
        t0 = time.perf_counter()
        fn()
        print(f"{fn.__name__} {time.perf_counter() - t0:6.1f}s", flush=True)
    Path(__file__).with_name("results_r2.json").write_text(
        json.dumps(OUT, indent=1, ensure_ascii=False, default=str), encoding="utf-8"
    )
    print(json.dumps(OUT, indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
