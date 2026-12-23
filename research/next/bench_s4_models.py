"""Scores the answers collected by s4/collect.py against s4/PROTOCOLE.md. No model is called. python bench_s4_models.py

T1, L1, E1/E2, M1, C1, R1, one section per model found in data/. Blocks of consecutive tasks are resampled when the tasks
of a run depend on each other.
"""

import json
import random
from itertools import product
from math import sqrt
from statistics import NormalDist, mean, stdev

from bench_need import tables, value
from common import HERE, engine, save

MODELS, SETS, SEED, DRAWS = ("granite", "gemma", "qwen"), ("banking77", "clinc150"), 4042026, 2000
E = engine("equilibrium")
SINGLES = {
    "M---": "nearest memories",
    "-V--": "second look",
    "--C-": "learned rule",
    "---K": "sentinel",
}


def read(name):
    path = HERE / "data" / f"{name}.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else None


def low_high(draws):
    s = sorted(draws)
    return [round(s[int(0.025 * len(s))], 4), round(s[int(0.975 * len(s)) - 1], 4)]


def share(draws):
    """One-sided p-value of a resampling test, never zero."""
    return round((sum(draws) + 1) / (len(draws) + 1), 4)


# ---------------------------------------------------------------- T1
def choose(effect, need, budget):
    score = {i: g * need[i[-1]] for i, g in effect.items()}
    return [i for i in sorted(score, key=score.get, reverse=True)[:budget] if score[i] > 0]


def transfer(reader, source, draws=300):
    """Success lost by the reader when its memories are chosen with the effects measured on the source."""
    credit, gaps = engine("credit"), []

    def once(rng, resample):
        mix = rng.sample(reader, len(reader))
        learn, late = mix[: len(mix) // 2], mix[len(mix) // 2 :]
        other = rng.sample(source, len(learn))
        if resample:
            learn, late, other = (rng.choices(r, k=len(r)) for r in (learn, late, other))
        own, far = (
            {i: v["effect"] for i, v in credit.credit(r, 0.05, 0.5)["items"].items()}
            for r in (learn, other)
        )
        test, got = tables(late), []
        for _ in range(4):
            weights = {s: rng.random() ** 2 + 0.02 for s in test}
            need = {s: w / sum(weights.values()) for s, w in weights.items()}
            for b in range(1, 7):
                a, c = (
                    value(test, need, choose(own, need, b)),
                    value(test, need, choose(far, need, b)),
                )
                if a is not None and c is not None:
                    got.append((a, c))
        return mean(a for a, _ in got), mean(c for _, c in got)

    rng = random.Random(SEED)
    plain = [once(rng, False) for _ in range(60)]
    gaps = [a - c for a, c in (once(rng, True) for _ in range(draws))]
    lost = mean(a - c for a, c in plain)
    return {
        "own_effects": round(mean(a for a, _ in plain), 4),
        "effects_of_the_other": round(mean(c for _, c in plain), 4),
        "lost": round(lost, 4),
        "interval": low_high(gaps),
        "p_lost_more_than_3_points": share([g >= 0.03 for g in gaps]),
    }


# ---------------------------------------------------------------- L1
def stale(d):
    e, n = d["episodes"], len(d["episodes"])
    tasks = [x["tasks"] for x in e]
    z = (mean(tasks) - 0.6 * 24) / max(stdev(tasks) / sqrt(n), 1e-9)
    false = sum(x["done"] and not x["right"] for x in e)
    return {
        "failure_with_a_stale_memory": round(d["detect"], 4),
        "failure_without": round(d["noise"], 4),
        "episodes": n,
        "questions": round(mean(tasks), 2),
        "one_by_one": 24,
        "fewer_questions": round(1 - mean(tasks) / 24, 4),
        "wrong_sets": round(false / n, 4),
        "found": round(mean(x["done"] and x["right"] for x in e), 4),
        "one_by_one_found": round(mean(x["alone_right"] for x in e), 4),
        "tokens": round(mean(x["tokens"] for x in e)),
        "one_by_one_tokens": round(mean(x["alone_tokens"] for x in e)),
        "cut": sum(x["cut"] for x in e) + sum(x["cut"] for x in d["rates"]),
        "holds": false / n <= 0.05 and mean(tasks) <= 0.6 * 24,
        "p": round(NormalDist().cdf(z), 4) if false / n <= 0.05 else 1.0,
    }


def stale2(d):
    e = d["episodes"]
    return {
        "failure_with_a_stale_memory": {str(i + 1): round(x, 3) for i, x in enumerate(d["detect"])},
        "failure_without": {str(i + 1): round(x, 3) for i, x in enumerate(d["noise"])},
        "episodes": len(e),
        "questions": round(mean(x["tasks"] for x in e), 2),
        "one_by_one": 24,
        "tokens": round(mean(x["tokens"] for x in e)),
        "wrong_sets": round(mean(x["done"] and not x["right"] for x in e), 4),
        "found": round(mean(x["done"] and x["right"] for x in e), 4),
    }


# ---------------------------------------------------------------- E1 and E2
def selfwritten(d):
    grid = sorted({p["q"] for p in d["probes"]})
    curve = [[q, mean(p["right"] for p in d["probes"] if p["q"] == q)] for q in grid]
    healthy, rows = curve[-1][1], {}
    for x in d["loops"]:
        v, start, last = x["verified"], x["start"], x["right"][-200:]
        seen, field = mean(last), E.line(curve, E.settle_at(curve, v, start))
        lineage = healthy * (v / (1 - (1 - v) * healthy) if v else 0.0)
        rows[f"start {start:.0%}, verified {v:.0%}"] = {
            "random_errors": round(field, 4),
            "lineage": round(lineage, 4),
            "observed": round(seen, 4),
            "inside": lineage - 0.03 <= seen <= field + 0.03,
        }
    return {
        "curve": {str(q): {"success": round(f, 4)} for q, f in curve},
        "ends": rows,
        "cut": sum(p["cut"] for p in d["probes"]) + sum(x["cut"] for x in d["loops"]),
        "E1_holds": all(abs(r["observed"] - r["random_errors"]) <= 0.05 for r in rows.values()),
        "E2_holds": all(r["inside"] for r in rows.values()),
        "largest_gap_to_random_errors": round(
            max(abs(r["observed"] - r["random_errors"]) for r in rows.values()), 4
        ),
    }


# ---------------------------------------------------------------- M1
def policy(d):
    """Second half of each run. Blocks of 25 tasks are resampled, the same ones for every policy."""
    runs, block = {(x["policy"], x["verified"]): x["right"] for x in d}, 25
    out, rng = {}, random.Random(SEED)
    for v in sorted({x["verified"] for x in d}):
        half = {w: r[len(r) // 2 :] for (w, u), r in runs.items() if u == v}
        blocks = {
            w: [mean(r[i : i + block]) for i in range(0, len(r), block)] for w, r in half.items()
        }
        every = range(len(blocks["marked"]))
        gap = [a - b for a, b in zip(blocks["marked"], blocks["everything"])]
        draws = [mean(gap[i] for i in rng.choices(every, k=len(every))) for _ in range(DRAWS)]
        out[f"{v:.0%} checked"] = {w: round(mean(r), 4) for w, r in half.items()} | {"gain": round(mean(gap), 4), "from": low_high(draws)[0], "to": low_high(draws)[1], "p": share([g <= 0.1 for g in draws])}  # fmt: skip
    return {"by_share": out, "cut": sum(x["cut"] for x in d), "holds": all(r["gain"] >= 0.1 for r in out.values()), "p": max(r["p"] for r in out.values())}  # fmt: skip


# ---------------------------------------------------------------- C1
def chain(d):
    arms, block = {x["arm"]: x["rows"] for x in d}, 25
    n = len(arms["----"])
    sums = {a: [(sum(r[0] for r in rows[i : i + block]), sum(r[1] for r in rows[i : i + block])) for i in range(0, n, block)] for a, rows in arms.items()}  # fmt: skip

    def cost(a, picks):
        return sum(sums[a][i][1] for i in picks) / max(1, sum(sums[a][i][0] for i in picks))

    rng, every = random.Random(SEED), range(n // block)
    draws = [rng.choices(every, k=len(every)) for _ in range(DRAWS)]
    table = {a: {"success": round(mean(r[0] for r in rows), 4), "tokens_per_right_task": round(cost(a, every)), "answered_without_model": round(mean(r[2] for r in rows), 4), "alarms": sum(r[4] for r in rows)} for a, rows in arms.items()}  # fmt: skip
    versus = {}
    for a, name in SINGLES.items():
        gaps = [cost("MVCK", p) - cost(a, p) for p in draws]
        versus[name] = {"tokens_saved_per_right_task": round(cost(a, every) - cost("MVCK", every)), "p": share([g >= 0 for g in gaps]),
                        "success_gained": round(table["MVCK"]["success"] - table[a]["success"], 4)}  # fmt: skip
    # effect of a piece: mean over the eight settings of the three others
    effect = {}
    for k, name in enumerate(SINGLES.values()):
        pairs = []
        for rest in product((0, 1), repeat=3):
            on = [*rest[:k], 1, *rest[k:]]
            off = [*rest[:k], 0, *rest[k:]]
            pairs.append(["".join(c if u else "-" for c, u in zip("MVCK", w)) for w in (on, off)])
        effect[name] = {
            "success": round(mean(table[a]["success"] - table[b]["success"] for a, b in pairs), 4),
            "tokens": round(
                mean(mean(r[1] for r in arms[a]) - mean(r[1] for r in arms[b]) for a, b in pairs)
            ),
        }
    best = min(
        (a for a in table if a != "MVCK again"), key=lambda a: table[a]["tokens_per_right_task"]
    )
    return {
        "arms": table,
        "full_against_each_piece": versus,
        "effect_of_each_piece": effect,
        "cheapest": best,
        "most_right": max(
            (a for a in table if a != "MVCK again"), key=lambda a: table[a]["success"]
        ),
        "noise_of_the_server": round(
            abs(table["MVCK"]["success"] - table["MVCK again"]["success"]), 4
        ),
        "cut": sum(r[3] for rows in arms.values() for r in rows),
        "p": max(v["p"] for v in versus.values()),
        "holds": all(
            v["tokens_saved_per_right_task"] > 0 and v["success_gained"] >= 0
            for v in versus.values()
        ),
    }


# ---------------------------------------------------------------- R1
def review(d):
    rows = []
    for t in d:
        first, again = t["votes"][0], t["again"]
        budget = first["in"] + first["out"] + again["in"] + again["out"]
        spent, used = 0, []
        for v in t["votes"]:
            if used and spent + v["in"] + v["out"] > budget:
                break
            spent += v["in"] + v["out"]
            used.append(v["said"])
        said = max(used, key=used.count)  # the earliest wins ties
        ok = lambda x, t=t: x == t["truth"]
        rows.append(
            (
                t["id"].rsplit(".", 1)[0],
                ok(first["said"]),
                ok(again["said"]),
                ok(said),
                budget,
                spent,
                len(used),
            )
        )
    groups = {}
    for r in rows:
        groups.setdefault(r[0], []).append(r[2] - r[3])
    rng, names = random.Random(SEED), sorted(groups)
    draws = [
        mean(x for g in rng.choices(names, k=len(names)) for x in groups[g]) for _ in range(DRAWS)
    ]
    answers = [a for t in d for a in (*t["votes"], t["again"])]
    lost = sum(a["cut"] or a["said"] is None for a in answers)
    return {
        "tasks": len(rows),
        "functions": len(names),
        "first_answer": round(mean(r[1] for r in rows), 4),
        "second_look": round(mean(r[2] for r in rows), 4),
        "majority_same_tokens": round(mean(r[3] for r in rows), 4),
        "answers_in_the_majority": round(mean(r[6] for r in rows), 2),
        "tokens_second_look": round(mean(r[4] for r in rows)),
        "tokens_majority": round(mean(r[5] for r in rows)),
        "gain": round(mean(r[2] - r[3] for r in rows), 4),
        "interval": low_high(draws),
        "p": share([g <= 0 for g in draws]),
        "cut_or_unreadable": round(lost / len(answers), 4),
        "void": lost / len(answers) > 0.02,
    }


# ---------------------------------------------------------------- the ten main hypotheses together
def holm(out):
    """Holm at 5 %. A claim about every model takes its worst p, "two models out of three" twice the second smallest."""
    stored = {k: read_result(k) for k in ("s4_portfolio", "s4_compose")}
    worst = lambda rows: max((r["p"] for r in rows), default=None)
    r1 = sorted(r["p"] for r in out["R1"].values() if not r["void"])
    rows = {
        "P1": (stored["s4_portfolio"]["P1"]["holds"], stored["s4_portfolio"]["P1"]["p"]),
        "P2": (stored["s4_portfolio"]["P2"]["holds"], stored["s4_portfolio"]["P2"]["p"]),
        "C2": (stored["s4_compose"]["C2"]["holds"], 1.0),
        "L1": (all(r["holds"] for r in out["L1"].values()), worst(out["L1"].values())),
        "M1": (all(r["holds"] for r in out["M1"].values()), worst(out["M1"].values())),
        "C1": (all(r["holds"] for r in out["C1"].values()), worst(out["C1"].values())),
        "R1": (sum(r["gain"] > 0 for r in out["R1"].values()) >= 2, min(1.0, 2 * r1[1]) if len(r1) > 1 else None),
        "T1": (all(r["lost"] <= 0.03 for k, r in out["T1"].items() if k.endswith("with qwen")),
               max((r["p_lost_more_than_3_points"] for k, r in out["T1"].items() if k.endswith("with qwen")), default=None)),
        "E1": (False, 1.0),  # refuted without any language model
        "E2": (all(r["E2_holds"] for r in out["E2"].values()), None if all(r["E2_holds"] for r in out["E2"].values()) else 1.0),
    }  # fmt: skip
    table, open_ = {}, True
    known = sorted((k for k in rows if rows[k][1] is not None), key=lambda k: rows[k][1])
    for rank, k in enumerate(known):
        limit = 0.05 / (len(rows) - rank)
        open_ = open_ and rows[k][1] <= limit
        table[k] = {"criterion_met": rows[k][0], "p": rows[k][1], "limit": round(limit, 5), "confirmed": open_ and rows[k][0]}  # fmt: skip
    return table | {k: {"criterion_met": v[0] if out.get(k) or (k == "E1") else None, "p": None, "limit": None, "confirmed": False} for k, v in rows.items() if k not in table}  # fmt: skip


def read_result(name):
    return json.loads((HERE / "results" / f"{name}.json").read_text("utf-8"))


def main():
    out, s3 = {"data": "real"}, read("credit-local")
    logs = {"qwen": s3} | {m: r for m in ("granite", "gemma") if (r := read(f"s4-reader-{m}"))}
    out["T1"] = {
        f"{a} reads, chosen with {b}": transfer(logs[a], logs[b])
        for a in logs
        for b in logs
        if a != b
    }
    out["T1_success_by_model"] = {
        m: {"success": round(mean(r["y"] for r in x), 4)} for m, x in logs.items()
    }
    for key, function, names in (("L1", stale, {m: f"s4-stale-{m}" for m in MODELS}), ("R1", review, {m: f"s4-review-{m}" for m in MODELS}),
                                 ("L2", stale2, {m: f"s4-stale2-{m}" for m in MODELS}),
                                 ("M1", policy, {m: f"s4-policy-{m}-banking77" for m in MODELS}),
                                 ("E2", selfwritten, {m: f"s4-self-{m}-banking77" for m in MODELS}),
                                 ("C1", chain, {f"{m} {s}": f"s4-chain-{m}-{s}-0" for m in MODELS for s in SETS})):  # fmt: skip
        out[key] = {k: function(d) for k, n in names.items() if (d := read(n))}
    out["models"] = {
        k: sorted({n.split()[0] for n in out[k]}) for k in ("L1", "R1", "M1", "E2", "C1")
    }
    out["main_hypotheses"] = holm(out)
    save("s4_models", out)


if __name__ == "__main__":
    main()
