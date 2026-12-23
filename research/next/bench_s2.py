"""S2 benchmarks that need no model. Protocol: s2/PROTOCOLE.md, sections 1, 2, 3, 5 and 6.

python bench_s2.py lifecycle|intent|epistemic|cascade [seed]
python bench_s2.py semantic wine|cancer|digits [seed]     (needs scikit-learn, reads its bundled real datasets)
"""

import random
import sys
from itertools import product
from math import log2
from statistics import mean

from common import engine, outcomes, save

VALIDATION = 910023


# ---------------------------------------------------------------- 1. semantic contract, real tables
def information(column, target):
    n, joint, a, b = len(target), {}, {}, {}
    for x, y in zip(column, target):
        joint[x, y] = joint.get((x, y), 0) + 1
        a[x] = a.get(x, 0) + 1
        b[y] = b.get(y, 0) + 1
    return sum(c / n * log2(c * n / (a[x] * b[y])) for (x, y), c in joint.items())


def semantic(seed, name):
    import numpy as np
    from sklearn import datasets
    from sklearn.tree import DecisionTreeClassifier

    load = {"wine": "load_wine", "cancer": "load_breast_cancer", "digits": "load_digits"}[name]
    raw = getattr(datasets, load)()
    e, runs = engine("semantic_contract"), 20 if name == "digits" else 200
    size = {"wine": (70, 54), "cancer": (200, 180), "digits": (100, 700)}[name]
    rows = []
    for r in range(runs):
        order = np.random.default_rng(seed + r).permutation(len(raw.target))
        learn, cal, test = np.split(order, [size[0], sum(size)])
        cuts = np.quantile(raw.data[learn], [1 / 3, 2 / 3], axis=0)
        x = ((raw.data > cuts[0]).astype(int) + (raw.data > cuts[1])).tolist()
        y = raw.target.tolist()
        part = lambda ids, x=x, y=y: ([x[i] for i in ids], [y[i] for i in ids])
        (xl, yl), (xc, yc), (xt, yt) = part(learn), part(cal), part(test)
        fields = list(range(raw.data.shape[1]))
        out = e.contract(
            fields, xl, {"d": yl}, None, {"rows": xc, "decisions": {"d": yc}}, 0.05, 3000
        )
        tree = DecisionTreeClassifier(random_state=0).fit(xl, yl)
        guess = tree.predict(xt).tolist()

        def lookup(kept, fields=fields, xl=xl, yl=yl, xt=xt, yt=yt, guess=guess):
            cells = e.table(xl, yl, kept)
            said = [cells.get(tuple(q[f] for f in kept)) for q in xt]
            opened = mean(s is None for s in said)
            silent = mean(s is not None and s != t for s, t in zip(said, yt))
            right = mean((g if s is None else s) == t for s, g, t in zip(said, guess, yt))
            return {
                "right": right,
                "sent": len(kept) + opened * len(fields),
                "silent": silent,
                "opened": opened,
            }

        rank = sorted(fields, key=lambda f: -information([q[f] for q in xl], yl))
        used = len(set(tree.tree_.feature[tree.tree_.feature >= 0].tolist()))
        mine = lookup(out["fields"])
        limit = out["calibration"]["silent_error_at_most"]
        both = (
            [
                s != t and s is not None
                for q, t in zip(xc + xt, yc + yt)
                for s in [e.table(xl, yl, out["fields"]).get(tuple(q[f] for f in out["fields"]))]
            ]
            if name != "digits"
            else None
        )
        rows.append(
            {
                "contract": mine,
                "most_informative_fields": lookup(rank[: len(out["fields"])]),
                "all_fields_table": lookup(fields),
                "tree": {
                    "right": mean(g == t for g, t in zip(guess, yt)),
                    "sent": used,
                    "silent": None,
                    "opened": 0,
                },
                "bound": limit,
                "broken_on_test": mine["silent"] > limit,
                "broken_on_all_new_rows": None if both is None else mean(both) > limit,
                "optimal": out["optimal"],
            }
        )
    arms = {}
    for a in ("contract", "most_informative_fields", "all_fields_table", "tree"):
        arms[a] = {
            k: None if rows[0][a][k] is None else round(mean(q[a][k] for q in rows), 4)
            for k in ("right", "sent", "silent", "opened")
        }
    gone = [q["broken_on_all_new_rows"] for q in rows]
    save(
        f"s2_semantic_{name}",
        {
            "data": "real",
            "source": f"scikit-learn bundled {load}, three levels per field, cut points from the learning rows",
            "seed": seed,
            "partitions": runs,
            "rows": len(raw.target),
            "fields": raw.data.shape[1],
            "arms": arms,
            "mean_bound_on_silent_errors": round(mean(q["bound"] for q in rows), 4),
            "bound_broken_on_test": round(mean(q["broken_on_test"] for q in rows), 4),
            "bound_broken_on_all_new_rows": None if gone[0] is None else round(mean(gone), 4),
            "proved_minimal": round(mean(q["optimal"] for q in rows), 4),
        },
    )


# ---------------------------------------------------------------- 2. skill lifecycle, simulation
WORLDS = {  # success without the lesson, with it before the change, with it after
    "useless": (0.5, 0.5, 0.5),
    "harmful": (0.5, 0.35, 0.35),
    "helpful": (0.5, 0.7, 0.7),
    "helpful_then_harmful": (0.5, 0.7, 0.3),
}
TASKS, CHANGE, AUDIT = 800, 400, 0.2


def life(policy, world, rng, e):
    base, before, after = WORLDS[world]
    lesson, wins, seen, runs, good = e.Lesson(0.05, 200), 0, 0, 0, 0
    on, promoted, dropped = policy in ("always", "expires_after_200"), None, None
    for t in range(TASKS):
        a, b = int(rng.random() < (before if t < CHANGE else after)), int(rng.random() < base)
        if policy.startswith("lifecycle"):
            alert = policy.endswith("alert") and lesson.audit_all()
            paired = lesson.state == "trial" or alert or rng.random() < AUDIT
            event = lesson.observe(a, b) if paired else None
            good += a if on else b
            runs += 1 + paired
            if event:
                on = event == "promoted"
                promoted = t if on and promoted is None else promoted
                dropped = t if not on and t >= CHANGE and dropped is None else dropped
            continue
        if policy == "best_of_20" and seen < 20:
            seen, wins, runs, good = seen + 1, wins + a - b, runs + 2, good + b
            if seen == 20 and wins > 0:
                on, promoted = True, t
            continue
        if policy == "expires_after_200" and t == 200:
            on = False
        good += a if on else b
        runs += 1
    return (
        good / TASKS,
        runs / TASKS,
        promoted is not None,
        None if dropped is None else dropped - CHANGE,
        on,
    )


def lifecycle(seed, repeats=600):
    e, out = engine("skill_lifecycle"), {}
    for world in WORLDS:
        out[world] = {}
        for policy in (
            "never",
            "always",
            "expires_after_200",
            "best_of_20",
            "lifecycle",
            "lifecycle_alert",
        ):
            rng = random.Random(f"{seed}{world}")
            got = [life(policy, world, rng, e) for _ in range(repeats)]
            waits = sorted(g[3] for g in got if g[3] is not None)
            out[world][policy] = {
                "success": round(mean(g[0] for g in got), 4),
                "runs_per_task": round(mean(g[1] for g in got), 3),
                "promoted": round(mean(g[2] for g in got), 4),
                "in_use_at_the_end": round(mean(g[4] for g in got), 4),
                "median_tasks_to_retire": waits[len(waits) // 2] if waits else None,
            }
    # False retirement of a lesson that changed nothing, in disagreements.
    rng, waits = random.Random(seed), []
    for _ in range(300):
        lesson, n = e.Lesson(0.05, 200), 0
        lesson.state = "promoted"
        while lesson.state == "promoted" and n < 5000:
            lesson.observe(*rng.choice(((1, 0), (0, 1))))
            n += 1
        waits.append(n)
    save(
        "s2_lifecycle",
        {
            "data": "synthetic",
            "seed": seed,
            "repeats": repeats,
            "tasks": TASKS,
            "change_at": CHANGE,
            "audited_share": AUDIT,
            "worlds": out,
            "mean_disagreements_before_false_retirement": {
                "promised": 200,
                "observed": round(mean(waits), 1),
            },
        },
    )


# ---------------------------------------------------------------- 3. intent integrity, real register
def intent(_seed):
    e, rows, cases = engine("intent_integrity"), [], []
    for key, r in outcomes().items():
        model, domain, setup = key.rsplit("_", 2)
        if setup == "default":
            for t, line in enumerate(r["truth"]):
                for k, s in enumerate(line):
                    rows.append(
                        {
                            "model": model,
                            "domain": domain,
                            "task": f"{t}",
                            "trial": k,
                            "ok": int(s),
                        }
                    )
    models, domains = sorted({r["model"] for r in rows}), sorted({r["domain"] for r in rows})
    for m, d in product(models, domains):
        mine = [r for r in rows if (r["model"], r["domain"]) == (m, d)]
        if not mine:
            continue
        ask = {"population": {"model": [m], "domain": [d]}, "success": {"ok": [1]}}
        base = e.count(rows, ask["population"], ask["success"], None)
        mutated = {
            "other_domain": [
                r for x in domains if x != d for r in rows if (r["model"], r["domain"]) == (m, x)
            ],
            "all_domains": [r for r in rows if r["model"] == m],
            "all_models": [r for r in rows if r["domain"] == d],
            "last_trial_only": [r for r in mine if r["trial"] == 3],
            "first_trial_dropped": [r for r in mine if r["trial"] != 0],
        }
        for name, sub in mutated.items():
            cases.append((name, m, d, ask, (sum(r["ok"] for r in sub), len(sub)), base, True))
        solved = {}
        for r in mine:
            solved[r["task"]] = max(solved.get(r["task"], 0), r["ok"])
        cases.append(
            ("best_of_all_trials", m, d, ask, (sum(solved.values()), len(solved)), base, True)
        )
        k = base[0]
        never = sum(1 for v in solved.values() if not v)
        cases.append(("unsolved_tasks_dropped", m, d, ask, (k, base[1] - never * 4), base, True))
        cases.append(("same_question", m, d, ask, base, base, False))
    out = {}
    for name, _m, _d, ask, (k, n), base, material in cases:
        c = out.setdefault(
            name, {"cases": 0, "material": material, "recount": 0, "rate_only": 0, "explained": 0}
        )
        full = e.check(rows, ask, {"successes": k, "total": n})
        rate = e.check(rows, ask, {"rate": round(k / n, 3)})
        c["cases"] += 1
        c["recount"] += (k, n) != base
        c["rate_only"] += rate["verdict"] == "changed"
        c["explained"] += bool(full.get("explained_by"))
        c["explanations"] += len(full.get("explained_by", []))
        assert (full["verdict"] == "changed") == ((k, n) != base)
    # Figures that agree while their definition differs: only visible when alternatives are listed.
    save(
        "s2_intent",
        {
            "data": "real",
            "source": "tau2-bench published trajectories, reference outcomes",
            "register_rows": len(rows),
            "alarms_per_kind": out,
            "note": "the list of simple changes was extended after a first run on these same cases: `explained` is not "
            "an independent validation; `other_domain` sums two filters and stays unexplained when two domains remain",
            "declared_contract_comparison": {
                "undeclared_changes_detected": 0,
                "why": "the author does not declare them, so both contracts are identical",
            },
        },
    )


# ---------------------------------------------------------------- 5. epistemic boundary, simulation
def epistemic(seed, repeats=2000):
    e, rng, out = engine("epistemic_boundary"), random.Random(seed), {}
    weights, rates, tries = (0.5, 0.3, 0.2), (0.85, 0.6, 0.3), (40, 25, 15)
    truth = sum(w * p for w, p in zip(weights, rates))
    hide = {  # probability that a success / a failure loses its outcome
        "nothing_hidden": (0, 0),
        "hidden_at_random": (0.2, 0.2),
        "failures_hidden": (0.05, 0.5),
        "successes_hidden": (0.4, 0.0),
    }
    for name, (hs, hf) in hide.items():
        for last in ("all_kinds_tried", "hard_kind_never_tried"):
            hit = {"observed_only": 0, "boundary": 0}
            width = {"observed_only": 0.0, "boundary": 0.0}
            for _ in range(repeats):
                strata = []
                for i, (w, p, n) in enumerate(zip(weights, rates, tries)):
                    c = {"weight": w, "successes": 0, "failures": 0, "missing": 0}
                    for _ in range(0 if i == 2 and last == "hard_kind_never_tried" else n):
                        good = rng.random() < p
                        lost = rng.random() < (hs if good else hf)
                        c["missing" if lost else "successes" if good else "failures"] += 1
                    strata.append(c)
                seen = [s | {"missing": 0} for s in strata if s["successes"] + s["failures"]]
                total = sum(s["weight"] for s in seen)
                naive = e.interval([s | {"weight": s["weight"] / total} for s in seen], 0.05)
                for k, b in (("observed_only", naive), ("boundary", e.interval(strata, 0.05))):
                    hit[k] += b["low"] <= truth <= b["high"]
                    width[k] += b["high"] - b["low"]
            out[f"{name}, {last}"] = {
                k: {
                    "covered": round(hit[k] / repeats, 4),
                    "mean_width": round(width[k] / repeats, 4),
                }
                for k in hit
            }
    save(
        "s2_epistemic",
        {"data": "synthetic", "seed": seed, "repeats": repeats, "true_rate": truth, "cases": out},
    )


# ---------------------------------------------------------------- 6. cascades
def radius(m):
    v = [1.0] * len(m)
    for _ in range(200):
        w = [sum(a * b for a, b in zip(row, v)) for row in m]
        size = max(w) or 1e-300
        v = [x / size for x in w]
    return size


def poisson(rng, mu):
    n, t = 0, rng.expovariate(1)
    while t < mu:
        n, t = n + 1, t + rng.expovariate(1)
    return n


def cascade(seed):
    e, rng = engine("cascade"), random.Random(seed)
    surprises = calm = 0
    ratios, exact = [], 0
    for _ in range(400):
        k, r, h = rng.randint(2, 4), rng.randint(2, 3), 8
        regimes = [
            [[rng.random() ** 3 * 1.6 for _ in range(k)] for _ in range(k)] for _ in range(r)
        ]
        start = [1] * k
        got, sure, _ = e.worst(regimes, start, h)
        best = 0
        for order in product(range(r), repeat=h):
            x, work = start, k
            for o in order:
                x = [sum(a * b for a, b in zip(row, x)) for row in regimes[o]]
                work += sum(x)
            best = max(best, work)
        assert abs(got - best) < 1e-6 * best or not sure
        assert got >= best - 1e-6
        exact += sure
        ratios.append(got / best)
        if all(radius(m) < 1 for m in regimes):
            calm += 1
            alone = max(e.worst([m], start, h)[0] for m in regimes)
            surprises += best > 2 * alone
    # A workflow: 0 = task, 1 = review, 2 = repair. Normal: few repairs. Outage: reviews fail and repairs fan out.
    normal = [[0, 0, 0.1], [0.9, 0, 0.6], [0.1, 0.2, 0]]
    outage = [[0, 0.3, 0.2], [0.2, 0, 0.2], [0.8, 1.1, 0.3]]
    regimes, start, h = [normal, outage], [10, 0, 0], 12
    bound, sure, order = e.worst(regimes, start, h)
    open_share = e.throttle(regimes, start, h, 4)

    def simulate(share, order):
        x, work = start, sum(start)
        for r in order:
            x = [
                sum(poisson(rng, share * regimes[r][i][j] * x[j]) for j in range(3))
                for i in range(3)
            ]
            work += sum(x)
        return work

    save(
        "s2_cascade",
        {
            "data": "synthetic",
            "seed": seed,
            "random_fleets": 400,
            "bound_equals_exhaustive_search": exact,
            "largest_ratio_bound_over_truth": round(max(ratios), 9),
            "fleets_where_every_regime_dies_out": calm,
            "of_which_worst_mix_more_than_doubles_the_worst_regime": surprises,
            "workflow": {
                "regimes": {"normal": normal, "outage": outage},
                "radius": {"normal": round(radius(normal), 3), "outage": round(radius(outage), 3)},
                "tasks": sum(start),
                "horizon": h,
                "worst_mean_work": round(bound, 2),
                "exact": sure,
                "worst_order": order,
                "normal_only": round(e.worst([normal], start, h)[0], 2),
                "outage_only": round(e.worst([outage], start, h)[0], 2),
                "simulated_mean_worst_order": round(
                    mean(simulate(1, order) for _ in range(4000)), 2
                ),
                "share_let_through_for_4x": round(open_share, 4),
                "simulated_mean_with_that_share": round(
                    mean(simulate(open_share, order) for _ in range(4000)), 2
                ),
            },
        },
    )


if __name__ == "__main__":
    what, rest = sys.argv[1], sys.argv[2:]
    name = [rest.pop(0)] if what == "semantic" else []
    globals()[what](int(rest[0]) if rest else VALIDATION, *name)
