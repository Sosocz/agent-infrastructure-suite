"""Independent oracles for the R1-R10 proposals and the engines (agent: claude).

Read-only use of backend/engines. No database, no network, no ZIP, no exec.
Every oracle below is written from the specification, not from the engine code
or from the reference script's generators (different seeds, different shapes:
shuffled labels, non-uniform weights, conflicts, cycles, nondeterminism).

Run from the repository root:
    .venv/Scripts/python research/validation/oracles.py
Writes research/validation/results.json and exits 1 if any oracle disagrees.
"""

import hashlib
import json
import math
import random
import sys
import time
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal, getcontext
from fractions import Fraction
from itertools import product
from pathlib import Path
from statistics import NormalDist

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.engines import (
    ENGINE_VERSION,
    trust,
)
from backend.engines import contract as con
from backend.engines import coverage as cov
from backend.engines import datasets as ds
from backend.engines import economics as eco
from backend.engines import experiments as ex
from backend.engines import failures as fb
from backend.engines import knowledge as kn
from backend.engines import transfers as tr

SEED = 20261215
RESULTS: dict = {}
FINDINGS: dict = {}


def record(name, cases, bad, **extra):
    RESULTS[name] = {"cases": cases, "disagreements": len(bad), "examples": bad[:3], **extra}


def frac(r):
    return Fraction(int(r["num"]), int(r["den"]))


# ---------------------------------------------------------------- R2 / R3 coverage


DIGESTS = ["a" * 64, "b" * 64, "c" * 64, "A" * 64, "xyz", None]


def random_events(rng, items):
    events = []
    for _ in range(rng.randrange(0, 3 * len(items) + 2)):
        item = rng.choice(items)
        if rng.random() < 0.25:
            events.append(("agent", {"item": item, "status": rng.choice(["success", "failed"])}))
            continue
        status = rng.choices(
            ["success", "failed", "skipped", "impossible_for_epoch"], [6, 1, 1, 2]
        )[0]
        row = {"item": item, "status": status}
        if status == "success":
            row["sha256"] = rng.choices(DIGESTS, [8, 2, 1, 1, 1, 1])[0]
            row["format"] = rng.choice(["json", "json", "csv", None])
        events.append(("observer", row))
    return events


def batches_of(rng, events):
    out, i = [], 0
    while i < len(events):
        j = i + rng.randrange(1, 4)
        role = events[i][0]
        chunk = [e[1] for e in events[i:j] if e[0] == role]
        rest = [e for e in events[i:j] if e[0] != role]
        out.append((role, chunk))
        for r, row in rest:
            out.append((r, [row]))
        i = j
    rng.shuffle(out)
    return out


def oracle_states(items, events):
    """Spec v0.2 + R2: one distinct proof and no impossibility -> verified."""
    proofs = {i: set() for i in items}
    impossible = set()
    for role, row in events:
        if role != "observer":
            continue
        if row["status"] == "impossible_for_epoch":
            impossible.add(row["item"])
        elif row["status"] == "success":
            digest = row.get("sha256") or ""
            if len(digest) == 64 and all(c in "0123456789abcdef" for c in digest):
                proofs[row["item"]].add((digest, row.get("format") or "unknown"))
    verified, failed, conflict = set(), set(), set()
    for i in items:
        if len(proofs[i]) > 1 or (proofs[i] and i in impossible):
            conflict.add(i)
        elif proofs[i]:
            verified.add(i)
        elif i in impossible:
            failed.add(i)
    return verified, failed, conflict


def worlds(weights, verified, failed):
    total = sum(weights.values())
    unknown = [i for i in weights if i not in verified and i not in failed]
    base = sum(weights[i] for i in verified)
    values = []
    for mask in range(1 << len(unknown)):
        extra = sum(weights[u] for k, u in enumerate(unknown) if mask >> k & 1)
        values.append(Fraction(base + extra, total))
    return min(values), max(values)


THRESHOLDS = ["0.000000001", "0.25", "0.333333333", "0.5", "0.9", "0.999999999", "1"]


def check_coverage():
    rng = random.Random(SEED + 1)
    bad, cases, threshold_cases = [], 0, 0
    l_drops = h_rises = steps = 0
    for _ in range(3000):
        n = rng.randrange(1, 10)
        names = [f"t{rng.randrange(10**6)}-{k}" for k in range(n)]
        weights = {name: rng.choice([1, 2, 3, 7, 100, 999, 10**9]) for name in names}
        critical = rng.sample(names, rng.randrange(0, n + 1))
        events = random_events(rng, names)
        result = cov.coverage(weights, batches_of(rng, events), critical=critical)
        verified, failed, conflict = oracle_states(names, events)
        low, high = worlds(weights, verified, failed)
        got = (frac(result["coverage_lower"]), frac(result["coverage_upper"]))
        if got != (low, high) or set(result["conflicts"]) != conflict:
            bad.append({"weights": weights, "events": events, "engine": got, "oracle": (low, high)})
        if set(result["critical_missing"]) != set(critical) - verified:
            bad.append({"critical": critical, "events": events})
        for t in THRESHOLDS + [f"{rng.randrange(1, 1001)}/1000"]:
            q = Fraction(t)
            expected = "pass" if low >= q else "fail" if high < q else "unknown"
            target = t if "/" not in t else str(float(q))
            q2 = Fraction(target)
            expected = "pass" if low >= q2 else "fail" if high < q2 else "unknown"
            if cov.threshold(result, target) != expected:
                bad.append({"threshold": target, "bounds": (str(low), str(high))})
            threshold_cases += 1
        # R1/R3: the decision is a function of the event set (order, batching, duplicates).
        again = events + rng.sample(events, min(len(events), 3))
        rng.shuffle(again)
        other = cov.coverage(weights, batches_of(rng, again), critical=critical)
        keys = ("coverage_lower", "coverage_upper", "conflicts", "impossible_items", "missing")
        if any(
            sorted(map(str, other[k])) != sorted(map(str, result[k]))
            if isinstance(other[k], list)
            else other[k] != result[k]
            for k in keys
        ):
            bad.append({"invariance": events})
        # R3: monotonicity of the bounds when evidence is appended.
        prefix_low, prefix_high = Fraction(0), Fraction(1)
        for k in range(len(events) + 1):
            part = cov.coverage(weights, [(r, [row]) for r, row in events[:k]], critical=[])
            lo, hi = frac(part["coverage_lower"]), frac(part["coverage_upper"])
            if k:
                steps += 1
                l_drops += lo < prefix_low
                h_rises += hi > prefix_high
            prefix_low, prefix_high = lo, hi
        cases += 1
    record(
        "coverage_bounds_R2",
        cases,
        bad,
        threshold_cases=threshold_cases,
        append_steps=steps,
        lower_decreased=l_drops,
        upper_increased=h_rises,
    )
    # Minimal counterexample: an early "fail" (H < tau) is undone by later evidence.
    w = {"a": 1, "b": 1}
    first = cov.coverage(
        w, [("observer", [{"item": "a", "status": "impossible_for_epoch"}])], critical=["a"]
    )
    later = cov.coverage(
        w,
        [
            (
                "observer",
                [
                    {"item": "a", "status": "impossible_for_epoch"},
                    {"item": "a", "status": "success", "format": "json", "sha256": "a" * 64},
                ],
            )
        ],
        critical=["a"],
    )
    FINDINGS["F1_early_reject_reversible"] = {
        "before": {
            "threshold_1": cov.threshold(first, "1"),
            "impossible": first["impossible_items"],
        },
        "after_proof": {
            "threshold_1": cov.threshold(later, "1"),
            "impossible": later["impossible_items"],
            "conflicts": later["conflicts"],
        },
        "where": "backend/missions.py evaluate(): irreversible |= threshold_state=='fail' or "
        "critical & impossible_items",
    }


# ---------------------------------------------------------------- R4 economics


def check_economics():
    rng = random.Random(SEED + 2)
    bad, cases, fail_reverted = [], 0, 0
    for _ in range(2000):
        k = rng.randrange(1, 8)
        final = {f"c{i}": rng.choice([0, 1, 5, 10**6, rng.randrange(10**9)]) for i in range(k)}
        meta = {
            c: {
                "category": rng.choice(["model", "tool"]),
                "model": "m",
                "attempt": f"a{rng.randrange(3)}",
                "outcome": rng.choice(["success", "failed"]),
            }
            for c in final
        }
        stream = []
        for c, amount in final.items():
            if rng.random() < 0.7:
                stream.append(
                    {
                        "charge_id": c,
                        "basis": "estimated",
                        "amount_micros": rng.randrange(2 * amount + 2),
                        **meta[c],
                    }
                )
            if rng.random() < 0.8:
                stream.append(
                    {"charge_id": c, "basis": "billed", "amount_micros": amount, **meta[c]}
                )
        rng.shuffle(stream)
        # A finalized source vouches for every charge it sent; unseen charges do not exist.
        truth = sum(final[c] for c in {r["charge_id"] for r in stream})
        cap = rng.randrange(truth * 2 + 2)
        previous, failed_once = -1, False
        for j in range(len(stream) + 1):
            rows = stream[:j]
            bill = eco.costs(rows, expected=("s",), finalized=("s",) if j == len(stream) else ())
            billed = {r["charge_id"]: r["amount_micros"] for r in rows if r["basis"] == "billed"}
            if bill["cost_lower_micros"] != sum(billed.values()):
                bad.append({"rows": rows, "lower": bill["cost_lower_micros"]})
            if bill["cost_lower_micros"] > truth or bill["cost_lower_micros"] < previous:
                bad.append({"unsound_or_nonmonotone": rows})
            previous = bill["cost_lower_micros"]
            state = eco.budget_state(bill, cap)
            if failed_once and state != "fail":
                fail_reverted += 1
            failed_once |= state == "fail"
            if state == "fail" and truth <= cap:
                bad.append({"false_fail": rows, "cap": cap})
            if state == "pass" and truth > cap:
                bad.append({"false_pass": rows, "cap": cap})
            seen = {r["charge_id"] for r in rows}
            complete = j == len(stream) and all(c in billed for c in seen)
            if bill["ledger_complete"] != complete:
                bad.append({"complete": rows})
            if complete and bill["cost_upper_micros"] != sum(billed.values()):
                bad.append({"upper": rows})
        total_seen = eco.costs(stream)["total_micros"]
        validated = rng.randrange(0, 50)
        unit = eco.unit_cost(total_seen, validated)
        if (unit is None) != (validated == 0) or (
            unit and frac(unit) != Fraction(total_seen, validated)
        ):
            bad.append({"unit_cost": (total_seen, validated)})
        cases += 1
    record(
        "economics_bounds_R4",
        cases,
        bad,
        fail_reverted=fail_reverted,
        note="truth = every charge billed; a charge never billed counts at its final amount",
    )


# ---------------------------------------------------------------- R4b inspection plan


def brute_plan(weights, prices, deficit, mandatory):
    keys = sorted(weights)
    best = None
    for mask in range(1 << len(keys)):
        chosen = {k for i, k in enumerate(keys) if mask >> i & 1}
        if not set(mandatory) <= chosen or sum(weights[k] for k in chosen) < deficit:
            continue
        price = sum(prices[k] for k in chosen)
        best = price if best is None else min(best, price)
    return best


def dict_dp(weights, prices, deficit, mandatory):
    """Independent exact DP on raw gains (no gcd scaling, no backpointers)."""
    start = sum(weights[k] for k in mandatory)
    table = {min(deficit, start): sum(prices[k] for k in mandatory)}
    for key in weights:
        if key in mandatory:
            continue
        nxt = dict(table)
        for gain, price in table.items():
            g = min(deficit, gain + weights[key])
            if g not in nxt or price + prices[key] < nxt[g]:
                nxt[g] = price + prices[key]
        table = nxt
    return table.get(deficit) if deficit else table.get(min(deficit, start))


def check_inspection():
    rng = random.Random(SEED + 3)
    bad, cases = [], 0
    for _ in range(1500):
        n = rng.randrange(1, 11)
        scale = rng.choice([1, 1, 3, 1000])
        weights = {f"i{rng.randrange(10**5)}_{k}": scale * rng.randrange(1, 12) for k in range(n)}
        prices = {k: rng.choice([0, 1, 2, 5, rng.randrange(100)]) for k in weights}
        mandatory = rng.sample(sorted(weights), rng.randrange(0, min(3, n) + 1))
        deficit = rng.randrange(0, sum(weights.values()) + 2 * scale + 1)
        best = brute_plan(weights, prices, deficit, mandatory)
        alt = dict_dp(weights, prices, deficit, mandatory)
        got = eco.minimum_inspection(weights, prices, deficit, mandatory=mandatory)
        if best != alt:
            bad.append({"oracles_disagree": (weights, prices, deficit, mandatory)})
        if best is None:
            if got is not None:
                bad.append({"should_be_infeasible": (weights, deficit)})
        elif (
            got is None
            or got["cost_micros"] != best
            or len(set(got["items"])) != len(got["items"])
            or not set(mandatory) <= set(got["items"])
            or sum(weights[i] for i in got["items"]) < deficit
            or sum(prices[i] for i in got["items"]) != got["cost_micros"]
        ):
            bad.append(
                {
                    "weights": weights,
                    "prices": prices,
                    "deficit": deficit,
                    "mandatory": mandatory,
                    "engine": got,
                    "oracle": best,
                }
            )
        cases += 1
    # ChatGPT's greedy counterexample, recomputed.
    w, c = {"A": 9, "B": 5, "C": 5}, {"A": 5, "B": 4, "C": 4}
    greedy, gain = [], 0
    for key in sorted(w, key=lambda k: (Fraction(c[k], w[k]), k)):
        if gain >= 10:
            break
        greedy.append(key)
        gain += w[key]
    plan = eco.minimum_inspection(w, c, 10)
    # Scale: n=200 items, deficit 9 000 (1.8M DP cells, under the 2M guard), then above it.
    big = {f"x{i}": rng.randrange(1, 400) for i in range(200)}
    t0 = time.perf_counter()
    eco.minimum_inspection(big, {k: rng.randrange(1000) for k in big}, 9_000)
    elapsed = time.perf_counter() - t0
    try:
        eco.minimum_inspection(
            {f"y{i}": 1 for i in range(300)}, {f"y{i}": 1 for i in range(300)}, 250
        )
        eco.minimum_inspection(
            {f"z{i}": 30 + i % 2 for i in range(300)}, {f"z{i}": 1 for i in range(300)}, 7142
        )
        guard = "not_triggered"
    except ValueError as exc:
        guard = str(exc)
    record(
        "inspection_plan_R4b",
        cases,
        bad,
        greedy_counterexample={
            "greedy_items": greedy,
            "greedy_cost": sum(c[k] for k in greedy),
            "engine_items": plan["items"],
            "engine_cost": plan["cost_micros"],
        },
        seconds_n200_deficit9000=round(elapsed, 3),
        guard_300x7142=guard,
    )


# ---------------------------------------------------------------- R7 / R10 graphs


def random_dag(rng, n, p):
    labels = [f"n{rng.randrange(10**6)}_{k}" for k in range(n)]
    rng.shuffle(labels)  # label order is unrelated to the topological order
    graph = {v: [] for v in labels}
    for j in range(n):
        for i in range(j):
            if rng.random() < p:
                graph[labels[j]].append(labels[i])
    return graph, labels


def closure(graph, changed):
    """Warshall transitive closure on the child relation."""
    nodes = list(graph)
    idx = {v: i for i, v in enumerate(nodes)}
    reach = [[False] * len(nodes) for _ in nodes]
    for v, parents in graph.items():
        for p in parents:
            reach[idx[p]][idx[v]] = True
    for k in range(len(nodes)):
        rk = reach[k]
        for i in range(len(nodes)):
            if reach[i][k]:
                ri = reach[i]
                for j in range(len(nodes)):
                    if rk[j]:
                        ri[j] = True
    return set(changed) | {nodes[j] for c in changed for j in range(len(nodes)) if reach[idx[c]][j]}


def run_outputs(graph, order, fp, noisy=frozenset(), rng=None, cutoff=False):
    out = {}
    for v in order:
        own = fp[v] if not cutoff else fp[v].split("#")[0]
        salt = str(rng.random()) if v in noisy else ""
        payload = own + salt + "|" + ",".join(sorted(out[p] for p in graph[v]))
        out[v] = hashlib.sha256(payload.encode()).hexdigest()
    return out


def check_graphs():
    rng = random.Random(SEED + 4)
    bad, cases, cycles, plans = [], 0, 0, 0
    overhead = minimal = 0
    nondet_mismatch = nondet_runs = 0
    for _ in range(800):
        n = rng.randrange(1, 28)
        graph, order = random_dag(rng, n, rng.choice([0.05, 0.15, 0.4]))
        changed = set(rng.sample(order, rng.randrange(0, n + 1)))
        if tr.descendants(graph, changed) != closure(graph, changed):
            bad.append({"graph": graph, "changed": sorted(changed)})
        # Cycles (including self-loops) must be refused, never silently closed.
        if n >= 1:
            cyc = {v: list(ps) for v, ps in graph.items()}
            a = rng.choice(order)
            b = rng.choice(sorted(closure(graph, {a})))  # a descendant of a, or a itself
            if b not in cyc[a]:
                cyc[a].append(b)  # b is an ancestor of a (or a itself): edge b <- a closes a cycle
                try:
                    tr.descendants(cyc, {a})
                    bad.append({"cycle_accepted": cyc})
                except ValueError:
                    cycles += 1
        # plan(): remaining is a topological order of the unfinished subgraph.
        done = set()
        for v in order:
            if rng.random() < 0.5 and all(p in done for p in graph[v]):
                done.add(v)
        result = tr.plan(graph, sorted(done))
        pos = {v: i for i, v in enumerate(result["remaining"])}
        todo = set(order) - done
        ok = set(pos) == todo and all(pos[p] < pos[v] for v in todo for p in graph[v] if p in todo)
        ok &= set(result["ready"]) == {v for v in todo if all(p in done for p in graph[v])}
        ok &= set(result["required_results"]) == {p for v in todo for p in graph[v] if p in done}
        if not ok:
            bad.append({"plan": graph, "done": sorted(done)})
        plans += 1
        # R10: incremental revalidation vs a full deterministic recompute.
        before = {v: f"cfg{rng.randrange(3)}" for v in order}
        after = {}
        for v in order:
            r = rng.random()
            after[v] = (
                before[v] if r < 0.75 else before[v] + "#comment" if r < 0.9 else before[v] + "x"
            )
        authorized = {v for v in sorted(done) if rng.random() < 0.9}
        external = {v for v in order if rng.random() < 0.05}
        previous = {v: before[v] for v in sorted(done) if rng.random() < 0.95}
        rev = tr.revalidate(
            graph, sorted(done), previous, after, sorted(authorized), sorted(external)
        )
        out_prev = run_outputs(graph, order, before)
        out_cur = run_outputs(graph, order, after)
        truly_same = {v for v in done if out_prev[v] == out_cur[v]}
        reusable = set(rev["reusable"])
        if not reusable <= truly_same & authorized & set(previous) - external:
            bad.append({"unsound_reuse": sorted(reusable - truly_same)})
        # Early cutoff (a "#comment" edit leaves the output unchanged): minimal replay set.
        cut_prev = run_outputs(graph, order, before, cutoff=True)
        cut_cur = run_outputs(graph, order, after, cutoff=True)
        trusted = authorized & set(previous) - external
        minimal_reuse = {v for v in done if cut_prev[v] == cut_cur[v] and v in trusted}
        overhead += len(done - reusable)
        minimal += len(done - minimal_reuse)
        # Nondeterministic node: same fingerprint, different output on a fresh run.
        if done:
            noisy = {rng.choice(sorted(done))}
            fresh = run_outputs(graph, order, after, noisy, rng)
            again = run_outputs(graph, order, after, noisy, rng)
            nondet_runs += 1
            nondet_mismatch += any(fresh[v] != again[v] for v in reusable)
        cases += 1
    record(
        "graph_closure_R7_R10",
        cases,
        bad,
        cycles_refused=cycles,
        plans_checked=plans,
        replayed_engine=overhead,
        replayed_minimal_with_early_cutoff=minimal,
        runs_with_nondeterministic_node=nondet_runs,
        runs_where_reused_output_differs_from_fresh_run=nondet_mismatch,
    )


# ---------------------------------------------------------------- R8 tolerance


def check_tolerance():
    getcontext().prec = 6000
    rng = random.Random(SEED + 5)
    bad, cases, overflow = [], 0, 0

    def sample():
        kind = rng.random()
        if kind < 0.3:
            return rng.choice([1, -1]) * rng.randrange(2 ** rng.randrange(1, 1023))
        if kind < 0.6:
            return rng.uniform(-1, 1) * 10.0 ** rng.randrange(-300, 300)
        return float(rng.choice([0.0, 1.0, 0.1, 2.0**53, 1e-308, 5e-324, -0.0]))

    for _ in range(20000):
        a = sample()
        abs_tol = rng.choice([0.0, 0.0, 1e-9, 0.1, 1.0, float(rng.randrange(1000))])
        rel_tol = rng.choice([0.0, 0.0, 2.0**-52, 1e-9, 0.01, 0.5])
        span = max(Decimal(abs_tol), Decimal(rel_tol) * abs(Decimal(a)))
        mode = rng.random()
        if mode < 0.4 and isinstance(a, float) and math.isfinite(a + float(span)):
            b = a + float(span)
            b = math.nextafter(b, rng.choice([math.inf, -math.inf]))
        elif mode < 0.6 and isinstance(a, int):
            b = a + rng.choice([-1, 1]) * int(span) + rng.choice([-1, 0, 1])
        else:
            b = sample()
        if isinstance(b, int) and b.bit_length() > 1023:
            continue
        da, db = Decimal(a), Decimal(b)
        limit = max(Decimal(abs_tol), Decimal(rel_tol) * max(abs(da), abs(db)))
        expected = abs(db - da) <= limit
        try:
            got = ex.compare([a], [b], abs_tol=abs_tol, rel_tol=rel_tol)["within_tolerance"]
        except ValueError as exc:
            got = f"error:{exc}"
        if got == "error:metric_overflow" and abs(db - da) > Decimal(sys.float_info.max):
            overflow += 1
            continue
        if got != expected:
            bad.append({"a": repr(a), "b": repr(b), "abs": abs_tol, "rel": rel_tol, "engine": got})
        cases += 1
    surprise = ex.compare([1.0], [1.1], abs_tol=0.1)["within_tolerance"]
    chain = [
        ex.compare([x], [y], abs_tol=1)["within_tolerance"] for x, y in [(0, 1), (1, 2), (0, 2)]
    ]
    try:
        strings = ex.compare(["1.0"], ["1.1"], abs_tol="0.1")["within_tolerance"]
    except (ValueError, TypeError) as exc:
        strings = f"refused:{type(exc).__name__}:{exc}"
    record(
        "tolerance_R8",
        cases,
        bad,
        refused_overflow=overflow,
        float_boundary_1_0_vs_1_1_abs_0_1=surprise,
        non_transitive_0_1_2_abs_1=chain,
        decimal_strings=strings,
    )


# ---------------------------------------------------------------- R5 cohort bounds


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
    return min(1.0, math.exp(top) * sum(math.exp(t - top) for t in terms))


def clopper_pearson(k, n, alpha):
    def solve(f, target):
        lo, hi = 0.0, 1.0
        for _ in range(80):
            mid = (lo + hi) / 2
            if f(mid) > target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    upper = 1.0 if k == n else solve(lambda p: binom_cdf(k, n, p), alpha / 2)
    lower = 0.0 if k == 0 else 1 - solve(lambda q: binom_cdf(n - k, n, q), alpha / 2)
    return lower, upper


def check_cohort():
    rng = random.Random(SEED + 6)
    horizon, runs = 1000, 600
    radius = [None] + [
        math.sqrt((2 * math.log(n) + math.log(math.pi**2 / 3) - math.log(0.05)) / (2 * n))
        for n in range(1, horizon + 1)
    ]
    bad = []
    for n in (1, 7, 100, 999):
        for k in (0, n // 3, n):
            got = fb.anytime_hoeffding(k, n)
            want = [max(0.0, k / n - radius[n]), min(1.0, k / n + radius[n])]
            if any(abs(x - y) > 1e-12 for x, y in zip(got, want, strict=True)):
                bad.append({"k": k, "n": n, "engine": got, "oracle": want})
    z = NormalDist().inv_cdf(0.975)
    wilson_cache = {}

    def wilson(k, n):
        if (k, n) not in wilson_cache:
            c, d = k + z * z / 2, z * math.sqrt(k * (1 - k / n) + z * z / 4)
            wilson_cache[k, n] = ((c - d) / (n + z * z), (c + d) / (n + z * z))
        return wilson_cache[k, n]

    escape = {}
    for p in (0.01, 0.05, 0.2, 0.5):
        h = w = 0
        for _ in range(runs):
            k, out_h, out_w = 0, False, False
            for n in range(1, horizon + 1):
                k += rng.random() < p
                if not out_h and abs(k / n - p) > radius[n]:
                    out_h = True
                if not out_w and n >= 10:
                    lo, hi = wilson(k, n)
                    out_w |= not lo <= p <= hi
                if out_h and out_w:
                    break
            h += out_h
            w += out_w
        escape[str(p)] = {"anytime_hoeffding": h / runs, "wilson_peeking_every_n": w / runs}
    # Exact fixed-n coverage of Wilson (sum over the binomial law), n = 100.
    wilson_min = min(
        (
            sum(
                math.exp(
                    math.lgamma(101)
                    - math.lgamma(k + 1)
                    - math.lgamma(101 - k)
                    + k * math.log(p)
                    + (100 - k) * math.log1p(-p)
                )
                for k in range(101)
                if wilson(k, 100)[0] <= p <= wilson(k, 100)[1]
            ),
            p,
        )
        for p in [i / 1000 for i in range(1, 1000)]
    )
    widths = {}
    for k, n in [(5, 100), (0, 100), (50, 1000), (0, 1000)]:
        alpha_n = 6 * 0.05 / (math.pi**2 * n * n)
        cp = clopper_pearson(k, n, alpha_n)
        widths[f"{k}/{n}"] = {
            "anytime_hoeffding": fb.anytime_hoeffding(k, n),
            "clopper_pearson_same_union_bound": [round(cp[0], 6), round(cp[1], 6)],
            "wilson_fixed_n": [round(x, 6) for x in fb.wilson(k, n)],
        }
    zero = {n: (1 - 0.05 ** (1 / n), clopper_pearson(0, n, 0.10)[1]) for n in (10, 100, 1000)}
    record(
        "cohort_bounds_R5",
        len(bad) + 12,
        bad,
        runs_per_p=runs,
        horizon=horizon,
        alpha=0.05,
        simultaneous_miscoverage=escape,
        wilson_min_exact_coverage_n100=[round(wilson_min[0], 4), wilson_min[1]],
        widths=widths,
        zero_failure_bound_vs_one_sided_clopper_pearson={
            str(n): [round(a, 8), round(b, 8)] for n, (a, b) in zero.items()
        },
    )


# ---------------------------------------------------------------- R6 Merkle (RFC 9162)


def leaf(b):
    return hashlib.sha256(b"\x00" + b).digest()


def node(a, b):
    return hashlib.sha256(b"\x01" + a + b).digest()


def mth(blocks):
    if not blocks:
        return hashlib.sha256(b"").digest()
    if len(blocks) == 1:
        return leaf(blocks[0])
    k = 1 << (len(blocks) - 1).bit_length() - 1
    return node(mth(blocks[:k]), mth(blocks[k:]))


def rfc_path(m, blocks):
    if len(blocks) <= 1:
        return []
    k = 1 << (len(blocks) - 1).bit_length() - 1
    if m < k:
        return rfc_path(m, blocks[:k]) + [mth(blocks[k:])]
    return rfc_path(m - k, blocks[k:]) + [mth(blocks[:k])]


def rfc_verify(index, size, block, path, root):
    """RFC 9162 section 2.1.3.2."""
    if index >= size:
        return False
    fn, sn, r = index, size - 1, leaf(block)
    for p in path:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            r = node(p, r)
            if not fn & 1:
                while fn and not fn & 1:
                    fn >>= 1
                    sn >>= 1
        else:
            r = node(r, p)
        fn >>= 1
        sn >>= 1
    return sn == 0 and r == root


def check_merkle():
    rng = random.Random(SEED + 7)
    bad, cases, negatives = [], 0, 0
    for _ in range(700):
        size = rng.randrange(1, 8)
        data = bytes(rng.randrange(256) for _ in range(rng.randrange(0, size * 70)))
        blocks = [data[i : i + size] for i in range(0, len(data), size)]
        whole = ds.fingerprint(data, size)
        if (
            whole["merkle_root"] != mth(blocks).hex()
            or whole["sha256"] != hashlib.sha256(data).hexdigest()
        ):
            bad.append({"root": len(blocks)})
        cuts = sorted(rng.sample(range(len(data) + 1), min(len(data) + 1, rng.randrange(0, 6))))
        parts = [data[a:b] for a, b in zip([0, *cuts], [*cuts, len(data)], strict=True)]
        if ds.fingerprint_stream(parts, size) != whole:
            bad.append({"stream": cuts})
        if not blocks:
            cases += 1
            continue
        m = rng.randrange(len(blocks))
        proof = ds.fingerprint_stream(parts, size, index=m)
        mine = [h.hex() for h in rfc_path(m, blocks)]
        root = mth(blocks)
        if proof["path"] != mine:
            bad.append({"path": (len(blocks), m)})
        if not ds.verify_block(blocks[m], m, mine, whole):
            bad.append({"engine_rejects_rfc_path": (len(blocks), m)})
        if not rfc_verify(
            m, len(blocks), blocks[m], [bytes.fromhex(h) for h in proof["path"]], root
        ):
            bad.append({"rfc_rejects_engine_path": (len(blocks), m)})
        # Negative controls: every one must be refused.
        trials = []
        if mine:
            j = rng.randrange(len(mine))
            flipped = list(mine)
            flipped[j] = ("0" if mine[j][0] != "0" else "1") + mine[j][1:]
            trials.append((blocks[m], m, flipped, whole))
            trials.append(
                (blocks[m], m, mine[::-1], whole)
                if len(mine) > 1 and mine != mine[::-1]
                else (blocks[m], m, mine + [mine[0]], whole)
            )
        other = rng.randrange(len(blocks))
        if blocks[other] != blocks[m]:
            trials.append((blocks[m], other, mine, whole))
        trials.append((bytes(b ^ 1 for b in blocks[m]), m, mine, whole))
        grown = ds.fingerprint(data + b"\x00" * size, size)
        trials.append((blocks[m], m, mine, grown))
        for trial in trials:
            if ds.verify_block(*trial):
                bad.append({"accepted_forgery": (len(blocks), m)})
            negatives += 1
        cases += 1
    record("merkle_R6", cases, bad, negative_controls=negatives)


# ---------------------------------------------------------------- R10 trust


def kleene(values):
    return "reject" if False in values else "unknown" if None in values else "accept"


def check_trust():
    bad, cases, monotone = [], 0, 0
    for k in range(1, 6):
        for values in product([True, False, None], repeat=k):
            checks = {f"c{i}": v for i, v in enumerate(values)}
            got = trust.assess(checks)["decision"]
            if got != kleene(values):
                bad.append({"checks": checks, "engine": got})
            for i, v in enumerate(values):
                if v is None:
                    for refined in (True, False):
                        after = trust.assess({**checks, f"c{i}": refined})["decision"]
                        if got != "unknown" and after != got:
                            bad.append({"not_monotone": checks})
                        monotone += 1
            cases += 1
    rng = random.Random(SEED + 8)
    for _ in range(2000):
        policy = {
            f"p{i}": rng.choice(["critical", "major", "info"]) for i in range(rng.randrange(1, 6))
        }
        results = {key: rng.choice([True, False, None]) for key in policy if rng.random() < 0.8}
        required = [results.get(key) for key, level in policy.items() if level != "info"]
        try:
            got = trust.assess_profile(policy, results)["decision"]
        except ValueError as exc:
            got = f"error:{exc}"
        want = kleene(required) if required else "error:no_required_checks"
        if got != want:
            bad.append({"policy": policy, "results": results, "engine": got})
        cases += 1
    try:
        trust.assess_profile({"a": "critical"}, {"a": True, "extra": False})
        bad.append({"extra_result_accepted": True})
    except ValueError:
        pass
    record("trust_R10", cases, bad, refinements_checked=monotone)


def kleene_graph(graph, local):
    memo = {}

    def value(v):
        if v not in memo:
            values = [local.get(v)] + [value(p) for p in graph[v]]
            memo[v] = False if False in values else None if None in values else True
        return memo[v]

    return {v: value(v) for v in graph}


def check_checkgraph():
    """R10 incremental prototype (trust.CheckGraph) vs an independent recursive evaluation."""
    rng = random.Random(SEED + 12)
    bad, cases, visited, changed_total = [], 0, 0, 0
    for _ in range(300):
        graph, order = random_dag(rng, rng.randrange(1, 30), rng.choice([0.05, 0.2, 0.5]))
        local = {v: rng.choice([True, True, False, None]) for v in order if rng.random() < 0.8}
        view = trust.CheckGraph(graph, local)
        if view.snapshot() != kleene_graph(graph, local):
            bad.append({"initial": graph})
        for _ in range(25):
            delta = {
                v: rng.choice([True, False, None])
                for v in rng.sample(order, rng.randrange(1, min(4, len(order)) + 1))
            }
            before = view.snapshot()
            local.update(delta)
            visited += view.update(delta)
            after = view.snapshot()
            changed_total += sum(before[v] is not after[v] for v in order)
            if after != kleene_graph(graph, local):
                bad.append({"graph": graph, "delta": delta})
            cases += 1
    record(
        "checkgraph_R10_incremental", cases, bad, nodes_visited=visited, nodes_changed=changed_total
    )


# ---------------------------------------------------------------- R9 knowledge


def check_knowledge():
    rng = random.Random(SEED + 9)
    bad, cases = [], 0
    epoch = datetime(2026, 1, 1, tzinfo=UTC)
    for _ in range(4000):
        verified = epoch + timedelta(seconds=rng.randrange(10**6))
        ttl = rng.randrange(1, 10**5)
        delta = rng.choice([ttl, ttl - 1, ttl + 1, 0, -1, rng.randrange(-(10**5), 2 * 10**5)])
        now = verified + timedelta(seconds=delta)
        zone = timezone(timedelta(minutes=rng.randrange(-14 * 60, 14 * 60 + 1, 15)))
        inval, changed = rng.random() < 0.2, rng.random() < 0.3
        got = kn.status(
            verified.astimezone(zone), now, ttl, invalidated=inval, source_changed=changed
        )
        age = now.timestamp() - verified.timestamp()
        want = (
            "invalidated"
            if inval
            else "future"
            if age < 0
            else "expired"
            if age >= ttl
            else "revalidate"
            if changed
            else "valid"
        )
        if got["status"] != want or got["usable"] != (want == "valid"):
            bad.append({"age": age, "ttl": ttl, "engine": got["status"], "oracle": want})
        cases += 1
    for _ in range(1500):
        events, t = [], epoch
        for _ in range(rng.randrange(1, 6)):
            t += timedelta(seconds=rng.randrange(1, 1000))
            start = t + timedelta(seconds=rng.randrange(-500, 500))
            event = {
                "action": rng.choice(["verified", "verified", "invalidated"]),
                "at": t.isoformat(),
                "version": f"v{rng.randrange(3)}",
                "valid_from": start.isoformat(),
            }
            if rng.random() < 0.5:
                event["valid_until"] = (
                    start + timedelta(seconds=rng.randrange(1, 2000))
                ).isoformat()
            events.append(event)
        known = epoch + timedelta(seconds=rng.randrange(0, 6000))
        valid = epoch + timedelta(seconds=rng.randrange(-600, 6000))
        ttl = rng.randrange(1, 3000)
        version = rng.choice([None, "v0", "v1"])
        got = kn.as_of(events, known, valid, ttl, version=version)
        chosen = None
        for e in events:  # latest recorded assertion whose half-open interval covers `valid`
            rec, s = datetime.fromisoformat(e["at"]), datetime.fromisoformat(e["valid_from"])
            end = e.get("valid_until")
            covers = (
                rec <= known and s <= valid and (end is None or valid < datetime.fromisoformat(end))
            )
            if covers and (chosen is None or rec >= datetime.fromisoformat(chosen["at"])):
                chosen = e
        if chosen is None:
            want = "unknown"
        else:
            age = (valid - datetime.fromisoformat(chosen["valid_from"])).total_seconds()
            want = (
                "invalidated"
                if chosen["action"] == "invalidated"
                else "future"
                if age < 0
                else "expired"
                if age >= ttl
                else "revalidate"
                if version is not None and version != chosen["version"]
                else "valid"
            )
        if got["status"] != want:
            bad.append(
                {
                    "events": events,
                    "known": known.isoformat(),
                    "valid": valid.isoformat(),
                    "engine": got["status"],
                    "oracle": want,
                }
            )
        cases += 1
    record("knowledge_R9", cases, bad)


# ---------------------------------------------------------------- R5 FailureBank ranking


def check_failures():
    rng = random.Random(SEED + 10)
    words = ["timeout", "auth", "ssl", "quota", "parse", "json", "utf8", "dns", "retry", "oom"]
    bad, cases = [], 0
    for _ in range(1500):
        cases_ = [
            {
                "id": f"f{i:03d}",
                "environment": rng.choice(["prod", "dev"]),
                "task": " ".join(rng.sample(words, rng.randrange(1, 5))),
            }
            for i in range(30)
        ]
        query = " ".join(rng.sample(words, rng.randrange(1, 4)))
        limit = rng.randrange(1, 12)
        terms = set(query.split())
        scored = []
        for case in cases_:
            if case["environment"] != "prod":
                continue
            tokens = set(case["task"].split())
            if terms & tokens:
                scored.append((-Fraction(len(terms & tokens), len(terms | tokens)), case["id"]))
        want = [key for _, key in sorted(scored)[:limit]]
        got = [row["id"] for row in fb.search(cases_, query, "prod", limit)]
        if got != want:
            bad.append({"query": query, "engine": got, "oracle": want})
        cases += 1
    for f in range(30):
        for s in range(30):
            r = fb.risk(f, s)
            if f + s == 0:
                continue
            a, b = Fraction(1 + f), Fraction(1 + s)
            if (
                abs(r["mean"] - float(a / (a + b))) > 1e-15
                or abs(r["variance"] - float(a * b / ((a + b) ** 2 * (a + b + 1)))) > 1e-15
            ):
                bad.append({"risk": (f, s)})
            cases += 1
    record("failurebank_ranking_risk", cases, bad)


# ---------------------------------------------------------------- Contract (V1)


def check_contract():
    rng = random.Random(SEED + 11)
    bad, cases = [], 0
    for _ in range(5000):
        total = rng.randrange(1, 10**6)
        done = rng.randrange(0, total + 1)
        t = rng.choice(THRESHOLDS + [str(Fraction(done, total))[:12]])
        try:
            q = Fraction(t)
        except ValueError:
            continue
        if not 0 < q <= 1:
            continue
        violations = con.verdict(
            {"minimum_coverage": t},
            done=done,
            total=total,
            elapsed=timedelta(0),
            bill=0,
            settled=True,
            reviewed=True,
            formats=set(),
        )
        if ("coverage" in violations) != (Fraction(done, total) < q):
            bad.append({"done": done, "total": total, "threshold": t})
        cases += 1
    record("contract_threshold", cases, bad)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    started = time.perf_counter()
    for check in (
        check_coverage,
        check_economics,
        check_inspection,
        check_graphs,
        check_tolerance,
        check_cohort,
        check_merkle,
        check_trust,
        check_checkgraph,
        check_knowledge,
        check_failures,
        check_contract,
    ):
        t0 = time.perf_counter()
        check()
        print(f"{check.__name__:20s} {time.perf_counter() - t0:7.2f}s", flush=True)
    sources = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        for p in sorted((ROOT / "backend" / "engines").glob("*.py"))
    }
    report = {
        "engine_version": ENGINE_VERSION,
        "seed": SEED,
        "engine_sources_sha256_16": sources,
        "seconds": round(time.perf_counter() - started, 1),
        "results": RESULTS,
        "findings": FINDINGS,
    }
    out = Path(__file__).with_name("results.json")
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    failed = {k: v["disagreements"] for k, v in RESULTS.items() if v["disagreements"]}
    print(
        json.dumps(
            {k: {x: y for x, y in v.items() if x != "examples"} for k, v in RESULTS.items()},
            indent=1,
            default=str,
        )
    )
    print(json.dumps(FINDINGS, indent=1, default=str))
    print("DISAGREEMENTS:", failed or "none")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
