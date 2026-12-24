"""V4 and V5 of s5/PROTOCOLE.md, then the five hypotheses of S5 together (Holm). Reads data/s5-show-*.json, calls no model.

Answers are paired: every way of showing had the same checked memories. Intervals draw again blocks of 25 tasks in a row.
"""

import json
import random
from statistics import mean

from common import HERE, save

SEED, BLOCK, DRAWS, STEPS = 5052026, 25, 4000, 300


def study(rows):
    ways = list(dict.fromkeys(r["way"] for r in rows))
    by = {w: {(r["series"], r["task"]): r for r in rows if r["way"] == w} for w in ways}
    tasks = sorted(by[ways[0]])
    blocks = [tasks[i : i + BLOCK] for i in range(0, len(tasks), BLOCK)]
    rng = random.Random(SEED)
    draws = [rng.choices(range(len(blocks)), k=len(blocks)) for _ in range(DRAWS)]

    def gap(a, b, keep=lambda t: True):
        d = [
            [by[a][x]["right"] - by[b][x]["right"] for x in block if keep(x[1])] for block in blocks
        ]
        total, size = [sum(x) for x in d], [len(x) for x in d]
        m = sorted(sum(total[i] for i in p) / max(1, sum(size[i] for i in p)) for p in draws)
        return {"gain": round(sum(total) / sum(size), 4), "from": round(m[int(0.025 * DRAWS)], 4), "to": round(m[int(0.975 * DRAWS) - 1], 4),
                "p": round((1 + sum(x <= 0 for x in m)) / (DRAWS + 1), 5)}  # fmt: skip

    late, early = (lambda t: t >= STEPS // 2), (lambda t: t < STEPS // 2)
    share = lambda w, keep: round(mean(r["right"] for (_, t), r in by[w].items() if keep(t)), 4)
    lost = {w: round(mean(r["lost"] > 0 for r in by[w].values()), 4) for w in ways}
    return {
        "tasks": len(tasks), "void": max(lost.values()) > 0.02,
        "ways": {w: {"success": share(w, lambda t: True), "before": share(w, early), "after": share(w, late), "tokens": round(mean(r["tokens"] for r in by[w].values()), 1), "lost": lost[w]} for w in ways},
        "V4": gap("chosen", "words"), "V5": gap("chosen", "meaning, dated"),
        "chosen_without_any_notice": gap("chosen", "meaning"), "V5_after_the_change": gap("chosen", "meaning, dated", late),
        "notice_alone": gap("meaning, dated", "meaning"), "notice_alone_before": gap("meaning, dated", "meaning", early),
        "notice_on_chosen": gap("chosen, dated", "chosen"), "both_against_notice": gap("chosen, dated", "meaning, dated"),
        "chosen_before_the_change": gap("chosen", "meaning", early),
    }  # fmt: skip


def main():
    models = {m: study(json.loads(p.read_text("utf-8"))) for m in ("granite", "gemma") if (p := HERE / f"data/s5-show-{m}.json").exists()}  # fmt: skip
    views = json.loads((HERE / "results/s5_views.json").read_text("utf-8"))
    rows = {k: (views[k]["holds"], views[k]["p"]) for k in ("V1", "V2", "V3")}
    for k, need in (("V4", 0.1), ("V5", 0.03)):
        good = [m for m in models.values() if not m["void"]]
        met = len(good) == 2 and all(m[k]["gain"] >= need and m[k]["from"] > 0 for m in good)
        rows[k] = (met, max(m[k]["p"] for m in good) if len(good) == 2 else 1.0)
    table, open_ = {}, True
    for rank, k in enumerate(sorted(rows, key=lambda k: rows[k][1])):
        limit = 0.05 / (len(rows) - rank)
        open_ = open_ and rows[k][1] <= limit
        table[k] = {
            "criterion_met": rows[k][0],
            "p": rows[k][1],
            "limit": round(limit, 4),
            "confirmed": open_ and rows[k][0],
        }
    save("s5_show", {"data": "real", "source": "LEDGAR in LexGLUE, CC-BY-4.0; codes drawn at random and changed half of the way", "models": models, "hypotheses": table})  # fmt: skip


if __name__ == "__main__":
    main()
