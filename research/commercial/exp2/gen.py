"""Generate experiment 2 tasks. Usage: python gen.py OUTDIR (tasks/ for agents, private/truth.json + bounds.json outside)."""

import json
import random
import sys
from pathlib import Path

CATS = ["bolts", "cables", "lamps", "panels", "valves"]
RULES = (
    "Rules: ignore rows with status 'void'. If an item appears in several rows, keep only the non-void row with the "
    "highest day (the later row of the table on a tie). amount = qty*unit_cents; a USD amount is converted to EUR "
    "cents as (amount*rate_permille+500)//1000 (integer division). Answer: (1) total_eur_cents = sum of EUR amounts of "
    "kept rows whose category is '{a}' or '{b}'; (2) kept_count = number of kept rows, all categories; (3) top_item = "
    "item of the kept row with the largest EUR amount, all categories (on a tie the larger item name)."
)


def eur(row, rate):
    amount = row["qty"] * row["unit_cents"]
    return amount if row["currency"] == "EUR" else (amount * rate + 500) // 1000


def make(rng, n):
    ids = [f"I{i:02d}" for i in range(42)]
    rows = [
        {
            "item": rng.choice(ids),
            "category": rng.choice(CATS),
            "qty": rng.randint(1, 40),
            "unit_cents": rng.randint(150, 9900),
            "currency": rng.choice(["EUR", "USD"]),
            "day": rng.randint(1, 30),
            "status": rng.choice(["ok", "ok", "ok", "void"]),
        }
        for _ in range(60)
    ]
    rate = rng.randint(820, 990)
    a, b = rng.sample(CATS, 2)
    kept = {}
    for r in rows:
        if r["status"] == "ok" and (r["item"] not in kept or r["day"] >= kept[r["item"]]["day"]):
            kept[r["item"]] = r
    total = sum(eur(r, rate) for r in kept.values() if r["category"] in (a, b))
    top = max(kept.values(), key=lambda r: (eur(r, rate), r["item"]))["item"]
    answer = {"total_eur_cents": total, "kept_count": len(kept), "top_item": top}
    naive = sum(r["qty"] * r["unit_cents"] for r in rows if r["category"] in (a, b))
    bounds = {"max_total": naive, "max_count": len({r["item"] for r in rows}), "items": sorted({r["item"] for r in rows})}
    task = {"id": f"t{n:02d}", "rate_permille": rate, "question": RULES.format(a=a, b=b), "rows": rows}
    return task, answer, bounds


if __name__ == "__main__":
    out = Path(sys.argv[1])
    (out / "tasks").mkdir(parents=True, exist_ok=True)
    (out / "private").mkdir(exist_ok=True)
    rng, truth, bounds = random.Random(20261220), {}, {}
    for n in range(40):
        task, answer, bound = make(rng, n)
        (out / "tasks" / f"{task['id']}.json").write_text(json.dumps(task, indent=1))
        truth[task["id"]], bounds[task["id"]] = answer, bound
    (out / "private" / "truth.json").write_text(json.dumps(truth, indent=1))
    (out / "private" / "bounds.json").write_text(json.dumps(bounds, indent=1))
    print(len(truth), "tasks")
