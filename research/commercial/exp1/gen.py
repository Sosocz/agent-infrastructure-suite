"""Generate experiment 1 tasks. Usage: python gen.py OUTDIR  (writes tasks/ for agents, truth.json outside it)."""

import json
import random
import sys
from pathlib import Path

CATS = ["bolts", "cables", "lamps", "panels", "valves"]
NAMES = ["Ada", "Bram", "Cleo", "Dara", "Eli", "Faye", "Gus", "Hana", "Ivo", "Jun", "Kai", "Lea"]


def make(rng, n, v2=False):
    rows = [
        {
            "item": f"{rng.choice(NAMES)}-{i:02d}",
            "category": rng.choice(CATS),
            "qty": rng.randint(1, 40),
            "unit_cents": rng.randint(150, 9900),
        }
        for i in range(40 if v2 else 25)
    ]
    cat, k = rng.choice(CATS), rng.randint(10, 30)
    cats = rng.sample(CATS, 2)
    total = sum(
        r["qty"] * r["unit_cents"]
        for r in rows
        if r["category"] == (cats if v2 else [cat])[0] or (v2 and r["category"] == cats[1])
    )
    count = sum(r["qty"] >= k for r in rows)
    top = max(rows, key=lambda r: (r["qty"] * r["unit_cents"], r["item"]))["item"]
    q = (
        f"Table below (qty, unit price in cents). Answer: (1) total_cents = sum of qty*unit_cents for category "
        f"'{cat}'; (2) count = number of rows with qty >= {k}; (3) top_item = item with the largest qty*unit_cents."
    )
    if v2:
        q = (
            f"Table below (qty, unit price in cents). Answer: (1) total_cents = sum of qty*unit_cents over rows whose "
            f"category is '{cats[0]}' or '{cats[1]}'; (2) count = number of rows in the WHOLE table, any category, "
            f"with qty >= {k}; (3) top_item = item in the WHOLE table, any category, with the largest qty*unit_cents."
        )
    return {"id": f"t{n:02d}", "question": q, "rows": rows}, {
        "total_cents": total,
        "count": count,
        "top_item": top,
    }


if __name__ == "__main__":
    out = Path(sys.argv[1])
    (out / "tasks").mkdir(parents=True, exist_ok=True)
    v2 = "--v2" in sys.argv
    rng, truth = random.Random(20261219 if v2 else 20261218), {}
    for n in range(40):
        task, answer = make(rng, n, v2)
        (out / "tasks" / f"{task['id']}.json").write_text(json.dumps(task, indent=1))
        truth[task["id"]] = answer
    (out / "truth.json").write_text(json.dumps(truth, indent=1))
    print(len(truth), "tasks")
