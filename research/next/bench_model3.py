"""Sections A3, D and E1 of s3/PROTOCOLE.md, on answers of a real local model collected by s3/collect_model.py.

python bench_model3.py reason | credit | cache | windows | doubt
"""

import json
import random
import sys
from math import comb, exp, log
from statistics import mean

from common import HERE, engine, save

SEED, DELTA = 730017, 0.05
MODEL = "Qwen4-35B-A3B, GSQ-RCO-IQ3_S, abliterated by a third party, llama.cpp b13559, local"


def load(name):
    return json.loads((HERE / "data" / f"{name}.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- D
def outcome(row, rule):
    """(answer, tokens paid). Each provisional answer is paid, as well as the reasoning written so far."""
    kind, value = rule
    paid, last, same = 0, None, 0
    for cut, got in sorted((int(c), g) for c, g in row["cuts"].items()):
        if kind == "budget":
            if cut == value:
                return got["said"], cut + got["tokens"]
            continue
        paid += got["tokens"]
        same = same + 1 if got["said"] == last and got["said"] != "none" else 1
        last = got["said"]
        if same >= value:
            return last, cut + paid
    return row["final"], row["total"] + paid  # finished before the rule spoke


def reason():
    path = HERE / "data" / "reason-local.jsonl"
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    e = engine("frontier")
    families = {
        "budget": [("budget", c) for c in (1024, 512, 256, 128, 64, 32)],
        "agreement": [("agreement", k) for k in (4, 3, 2)],
    }
    name = lambda rule: f"{rule[0]}:{rule[1]}"

    def measure(rule, group):
        got = [outcome(r, rule) if rule else (r["final"], r["total"]) for r in group]
        return {
            "tokens_saved": 1 - sum(t for _, t in got) / sum(r["total"] for r in group),
            "right": mean(a == r["truth"] for (a, _), r in zip(got, group)),
            "lost": mean(r["final"] == r["truth"] != a for (a, _), r in zip(got, group)),
        }

    table = {
        name(rule): {k: round(v, 4) for k, v in measure(rule, rows).items()}
        for rules in families.values()
        for rule in rules
    }
    chosen = {}
    for limit in (0.05, 0.1):
        rng, runs = (
            random.Random(SEED),
            {k: [] for k in ("only_budget", "only_agreement", "certified_choice")},
        )
        for _ in range(400):
            mix = rng.sample(rows, len(rows))
            learn, test = mix[: len(mix) // 2], mix[len(mix) // 2 :]

            def walk(rules, delta, learn=learn, limit=limit):
                losses = [
                    [int(r["final"] == r["truth"] != outcome(r, rule)[0]) for r in learn]
                    for rule in rules
                ]
                got = e.frontier(losses, limit, delta)["chosen"]
                return None if got is None else rules[got]

            both = [r for r in (walk(rules, DELTA / 2) for rules in families.values()) if r]
            pick = max(both, key=lambda r: measure(r, learn)["tokens_saved"], default=None)
            for key, rule in (
                ("only_budget", walk(families["budget"], DELTA)),
                ("only_agreement", walk(families["agreement"], DELTA)),
                ("certified_choice", pick),
            ):
                runs[key].append((rule is not None, measure(rule, test)))
        chosen[f"at most {limit:.0%} lost"] = {
            k: {
                "answers": round(mean(a for a, _ in v), 4),
                "tokens_saved": round(mean(m["tokens_saved"] for _, m in v), 4),
                "promise_broken": round(mean(m["lost"] > limit for _, m in v), 4),
            }
            for k, v in runs.items()
        }
    extra = {}
    if (HERE / "data" / "direct-local.json").exists():
        voted, rng = {r["id"]: r for r in load("direct-local")}, random.Random(SEED)
        pairs = [(r, voted[r["id"]]) for r in rows if r["id"] in voted]
        top = lambda d: max(d["said"], key=d["said"].count) == d["truth"]
        gap = [int(r["final"] == r["truth"]) - int(top(d)) for r, d in pairs]
        draws = sorted(mean(rng.choices(gap, k=len(gap))) for _ in range(4000))
        extra["same_questions"] = {
            "one reasoning": {"right": round(mean(r["final"] == r["truth"] for r, _ in pairs), 4), "tokens": round(mean(r["total"] for r, _ in pairs), 1)},
            "one direct answer": {"right": round(mean(x == d["truth"] for _, d in pairs for x in d["said"]), 4), "tokens": round(mean(x for _, d in pairs for x in d["tokens"]), 1)},
            f"majority of {len(pairs[0][1]['said'])}": {"right": round(mean(top(d) for _, d in pairs), 4), "tokens": round(mean(sum(d["tokens"]) for _, d in pairs), 1)},
        }  # fmt: skip
        extra["reasoning_minus_majority"] = {
            "gap": round(mean(gap), 4),
            "from": round(draws[100], 4),
            "to": round(draws[3899], 4),
        }
    save("s3_reason", extra | {
        "data": "real", "model": MODEL + ", reasoning on, temperature 0", "questions": len(rows),
        "full_reasoning": {
            "right": round(mean(r["final"] == r["truth"] for r in rows), 4),
            "mean_tokens": round(mean(r["total"] for r in rows), 1),
            "not_finished_at_2048": sum(not r["closed"] for r in rows),
        },
        "rules": table, "certified": chosen,
        "note": "halves are drawn again from the same questions: the noise of the test half counts against the promise",
    })  # fmt: skip


# ---------------------------------------------------------------- E1
def sign(won, lost, risk):
    n, top = won + lost, max(won, lost)
    p = sum(comb(n, k) for k in range(top, n + 1)) / 2**n if n else 1.0
    return "open" if p > risk else "helps" if won > lost else "harms"


def credit():
    log, pairs = load("credit-local"), load("credit-effects-local")
    items = sorted({i for r in log for i in r["shown"]})
    e, at = engine("credit"), {}
    for n in (400, 800, len(log)):
        at[n] = e.credit([{k: r[k] for k in ("y", "shown", "q")} for r in log[:n]], DELTA, 0.5)[
            "items"
        ]
    out = {}
    for i in items:
        mine = [r for r in pairs if r["item"] == i]
        won = sum(r["all"] > r["all_but_it"] for r in mine)
        lost = sum(r["all"] < r["all_but_it"] for r in mine)
        out[i] = {
            "effect": round(at[len(log)][i]["effect"], 4),
            "at_least": round(at[len(log)][i]["at_least"], 4), "at_most": round(at[len(log)][i]["at_most"], 4),
            "verdict": at[len(log)][i]["verdict"],
            "verdict_after_400": at[400][i]["verdict"], "verdict_after_800": at[800][i]["verdict"],
            "reference_effect_other_notes_drawn": round(mean(r["some_and_it"] - r["some"] for r in mine), 4),
            "effect_when_all_the_rest_is_shown": round(mean(r["all"] - r["all_but_it"] for r in mine), 4),
            "one_removed_verdict": sign(won, lost, DELTA / (2 * len(items))),
        }  # fmt: skip
    wanted = {"right": "helps", "copy": "helps", "old": "harms", "note": "open"}
    good = lambda key: round(mean(v[key] == wanted[i.rstrip("0123")] for i, v in out.items()), 4)
    whole = [r["all"] for r in pairs]
    save("s3_credit_real", {
        "data": "real", "model": MODEL + ", reasoning off, temperature 1",
        "setting": "invented routing rules of a help desk, notes right, copied, outdated or unrelated; answers come from the model",
        "tasks": len(log), "calls_of_the_reference": 4 * len(pairs), "calls_of_one_removed": 2 * len(pairs),
        "success": {"notes_drawn_at_random": round(mean(r["y"] for r in log), 4), "all_notes_shown": round(mean(whole), 4)},
        "classified_as_designed": {"random_showing": good("verdict"), "random_showing_after_800": good("verdict_after_800"), "one_removed": good("one_removed_verdict")},
        "reference_inside_interval": sum(v["at_least"] <= v["reference_effect_other_notes_drawn"] <= v["at_most"] for v in out.values()),
        "items": out,
    })  # fmt: skip


# ---------------------------------------------------------------- A3
def cache():
    runs = {
        p.name.split("-")[1]: load(p.name[:-5]) for p in (HERE / "data").glob("cache-*-local.json")
    }
    for run in runs.values():  # the model sometimes writes the name in bold
        for r in run["rows"]:
            r["said"] = r["said"].strip("*`() \n")
    base = runs["f16"]["rows"]
    out = {}
    for kind, run in runs.items():
        out[kind] = {
            "right": round(mean(r["said"] == r["truth"] for r in run["rows"]), 4),
            "answer_changed": round(
                mean(a["said"] != b["said"] for a, b in zip(base, run["rows"])), 4
            ),
            "good_answers_lost": sum(
                a["said"] == a["truth"] != b["said"] for a, b in zip(base, run["rows"])
            ),
            "seconds": run["seconds"],
        }
    save("s3_cache_large", {
        "data": "real", "model": MODEL, "files": len(base), "prompt_tokens": round(mean(r["prompt"] for r in base)),
        "question": "which function is defined right after this one", "types": out,
    })  # fmt: skip


# ---------------------------------------------------------------- E2b and I
def windows():
    rows = [r for stream in load("windows-local") for r in stream]
    arms, out = list(rows[0]["right"]), {}
    for arm in arms:
        part = lambda late, key="right", arm=arm: round(
            mean(r[key][arm] for r in rows if (r["task"] >= 50) == late), 4
        )
        out[arm] = {
            "before_the_change": part(False), "after_the_change": part(True),
            "tokens_per_task": round(mean(r["tokens"][arm] for r in rows), 1),
        }  # fmt: skip
    streams = {}
    for r in rows:
        streams.setdefault((r["domain"], r["repeat"]), []).append(r)
    rng, gaps = random.Random(SEED), {}
    for arm in arms[1:]:  # paired by task inside each stream, blocks of ten tasks
        blocks = [
            mean(r["right"][arm] - r["right"]["last_10"] for r in s[k : k + 10])
            for s in streams.values() for k in range(0, len(s), 10)
        ]  # fmt: skip
        draws = sorted(mean(rng.choices(blocks, k=len(blocks))) for _ in range(4000))
        gaps[arm] = {
            "gap": round(mean(blocks), 4),
            "from": round(draws[100], 4),
            "to": round(draws[3899], 4),
        }
    save("s3_windows", {
        "data": "real", "model": MODEL + ", reasoning off, temperature 0", "streams": len(streams), "tasks": len(rows),
        "arms": out, "difference_with_last_10": gaps,
        "alarms": [{"stream": f"{d} {n}", "at_task": [r["task"] for r in s if r["alarm"]]} for (d, n), s in streams.items()],
    })  # fmt: skip


# ---------------------------------------------------------------- G
def fit(xs, ys, ridge=1.0, steps=30):
    """Logistic regression by Newton's method, small ridge, intercept free."""
    k = len(xs[0]) + 1
    w, rows = [0.0] * k, [[1.0, *x] for x in xs]
    for _ in range(steps):
        g = [-ridge * w[i] if i else 0.0 for i in range(k)]
        h = [
            [(ridge if i == j and i else 1e-9 if i == j else 0.0) for j in range(k)]
            for i in range(k)
        ]
        for r, y in zip(rows, ys):
            p = guess(w, r)
            for i in range(k):
                g[i] += (y - p) * r[i]
                for j in range(k):
                    h[i][j] += p * (1 - p) * r[i] * r[j]
        for i in range(k):  # solve h d = g
            for j in range(i + 1, k):
                f = h[j][i] / h[i][i]
                g[j] -= f * g[i]
                h[j] = [a - f * b for a, b in zip(h[j], h[i])]
        d = [0.0] * k
        for i in reversed(range(k)):
            d[i] = (g[i] - sum(h[i][j] * d[j] for j in range(i + 1, k))) / h[i][i]
        w = [a + b for a, b in zip(w, d)]
    return w


def guess(w, row):
    return 1 / (1 + exp(-max(-30.0, min(30.0, sum(a * b for a, b in zip(w, row))))))


def doubt():
    rows = load("doubt-local")
    data = []
    for r in rows:
        yes = sum(exp(p) for t, p in r["first"] if t.strip().lower() == "yes")
        no = sum(exp(p) for t, p in r["first"] if t.strip().lower() == "no")
        said = (yes + 1e-6) / (yes + no + 2e-6)
        data.append(
            (
                r["said"].count(r["kept"]) / len(r["said"]),
                log(said / (1 - said)) / 4,
                int(r["kept"] == r["truth"]),
            )
        )
    rng = random.Random(SEED)
    order = rng.sample(range(len(data)), len(data))
    models = {
        "votes": lambda d: [d[0]],
        "declared": lambda d: [d[1]],
        "votes_and_declared": lambda d: [d[0], d[1]],
    }
    loss = {k: [0.0] * len(data) for k in (*models, "average_rate")}
    for fold in range(10):
        test = set(order[fold::10])
        learn = [d for i, d in enumerate(data) if i not in test]
        rate = (sum(d[2] for d in learn) + 0.5) / (len(learn) + 1)
        for i in test:
            loss["average_rate"][i] = -log(rate if data[i][2] else 1 - rate)
        for k, f in models.items():
            w = fit([f(d) for d in learn], [d[2] for d in learn])
            for i in test:
                p = min(1 - 1e-6, max(1e-6, guess(w, [1.0, *f(data[i])])))
                loss[k][i] = -log(p if data[i][2] else 1 - p)
    gain = [a - b for a, b in zip(loss["votes"], loss["votes_and_declared"])]
    draws = sorted(mean(rng.choices(gain, k=len(gain))) for _ in range(4000))
    low, high = draws[100], draws[3899]
    first = [int(r["said"][0] == r["truth"]) for r in rows]
    second = [int(r["again"] == r["truth"]) for r in rows]
    net = [b - a for a, b in zip(first, second)]
    moves = sorted(mean(rng.choices(net, k=len(net))) for _ in range(4000))
    save("s3_doubt", {
        "second_thought": {
            "right_before": round(mean(first), 4), "right_after": round(mean(second), 4),
            "good_answers_spoiled": sum(a > b for a, b in zip(first, second)), "bad_answers_corrected": sum(a < b for a, b in zip(first, second)),
            "answers_changed": round(mean(r["again"] != r["said"][0] for r in rows), 4),
            "net": round(mean(net), 4), "from": round(moves[100], 4), "to": round(moves[3899], 4),
            "majority_of_5": round(mean(r["kept"] == r["truth"] for r in rows), 4),
        },
        "data": "real", "model": MODEL + ", reasoning off", "questions": len(rows), "answers_per_question": len(rows[0]["said"]), "answers_cut": sum(r["cut"] for r in rows),
        "right": round(mean(d[2] for d in data), 4), "log_loss": {k: round(mean(v), 4) for k, v in loss.items()},
        "gain_of_the_declared_doubt": {"gain": round(mean(gain), 4), "from": round(low, 4), "to": round(high, 4)},
        "verdict": "refuted" if mean(gain) >= 0.01 and low > 0 else "supported" if high < 0.01 else "open",
    })  # fmt: skip


if __name__ == "__main__":
    globals()[sys.argv[1]]()
