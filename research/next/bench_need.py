"""Section H of s3/PROTOCOLE.md, on the log collected for E1. No new call to the model. python bench_need.py

One half of the log measures the effect of each note. A choice of notes is then judged on the other half: the mean
outcome of the tasks where the notes shown for the service were exactly those of the choice.
"""

import json
import random
from statistics import mean

from common import HERE, engine, save

SEED, PROFILES, BUDGETS = 730017, 200, range(1, 7)
RULES = ("gain_times_need", "gain_only", "need_only", "random")


def tables(rows):
    """service -> set of notes shown -> outcomes. The service is read in the last character of the note names."""
    out = {}
    for r in rows:
        service = next(iter(r["shown"]))[-1]
        shown = frozenset(i for i, a in r["shown"].items() if a)
        out.setdefault(service, {}).setdefault(shown, []).append(r["y"])
    return out


def value(table, need, chosen):
    """None when one of the needed cells was never seen."""
    total = 0.0
    for service, share in need.items():
        cell = table[service].get(frozenset(i for i in chosen if i[-1] == service))
        if not cell:
            return None
        total += share * mean(cell)
    return total


def greedy(table, need, items, budget):
    best, left = [], list(items)
    for _ in range(budget):
        options = [(v, i) for i in left if (v := value(table, need, [*best, i])) is not None]
        now = value(table, need, best)
        if not options or (now is not None and max(options)[0] <= now):
            break
        best.append(max(options)[1])
        left.remove(best[-1])
    return best


def judge(split):
    """split(rng) -> rows to learn from, rows to judge on."""
    rng, names = random.Random(SEED), (*RULES, "sets_compared", "best_in_hindsight")
    e, unseen = engine("credit"), 0
    got = {b: {k: [] for k in names} for b in BUDGETS}
    for _ in range(PROFILES):
        learn, late = split(rng)
        test, items = tables(late), sorted({i for r in learn for i in r["shown"]})
        effect = {i: v["effect"] for i, v in e.credit(learn, 0.05, 0.5)["items"].items()}
        weights = {s: rng.random() ** 2 + 0.02 for s in test}  # uneven use of the services
        need = {s: w / sum(weights.values()) for s, w in weights.items()}
        score = {
            "gain_times_need": {i: effect[i] * need[i[-1]] for i in items},
            "gain_only": effect,
            "need_only": {i: need[i[-1]] + 1e-6 * rng.random() for i in items},
            "random": {i: rng.random() for i in items},
        }
        for b in BUDGETS:
            row = {
                k: value(test, need, [i for i in sorted(items, key=s.get, reverse=True)[:b] if s[i] > 0])
                for k, s in score.items()
            }  # fmt: skip
            # added after the first reading of the first log: whole sets are compared, so copies are seen
            row["sets_compared"] = value(test, need, greedy(tables(learn), need, items, b))
            row["best_in_hindsight"] = value(test, need, greedy(test, need, items, b))
            if None in row.values():
                unseen += 1
                continue
            for k, v in row.items():
                got[b][k].append(v)
    return {
        "draws_dropped_for_an_unseen_cell": unseen,
        "success_by_budget": {f"{b} notes": {k: round(mean(v), 4) for k, v in r.items()} for b, r in got.items()},
        "mean_success": {k: round(mean(x for r in got.values() for x in r[k]), 4) for k in names},
    }  # fmt: skip


if __name__ == "__main__":
    read = lambda name: json.loads((HERE / "data" / f"{name}.json").read_text(encoding="utf-8"))
    log = read("credit-local")

    def halves(rng):
        mix = rng.sample(log, len(log))
        return mix[: len(mix) // 2], mix[len(mix) // 2 :]

    out = {"data": "real", "tasks": len(log), "profiles_of_use": PROFILES} | judge(halves)
    out["note"] = "best_in_hindsight looks at the judged half: it is optimistic"
    if (HERE / "data" / "confirm-local.json").exists():
        new = read("confirm-local")
        out["confirmation"] = {"new_tasks": len(new)} | judge(lambda rng: (log, new))
    save("s3_need", out)
