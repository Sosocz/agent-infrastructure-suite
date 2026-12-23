"""Sections A3, D and E1 of s3/PROTOCOLE.md, on answers of a real local model collected by s3/collect_model.py.

python bench_model3.py reason | credit | cache
"""

import json
import random
import sys
from math import comb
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
    save("s3_reason", {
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


if __name__ == "__main__":
    globals()[sys.argv[1]]()
