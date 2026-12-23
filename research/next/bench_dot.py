"""The finite cases of PROTOCOLE-DOT.md (ais-rd, research/laboratoire/s2), written there and never run.

Two exhaustive worlds, temperature and invoice, with distractors and derived fields; the task then changes.
Then a wide synthetic world, and the five intent cases. The language-model part is in bench_model.py memory.
"""

import gzip
import json
import random
from itertools import combinations, product

from common import engine, save

SEED = 630127


def world(name):
    if name == "temperature":
        fields = ["peak", "minutes", "tolerance", "sensor", "colour", "over_tolerance"]
        rows = [
            [p, m, t, s, c, p > t]
            for p, m, t, s, c in product((4, 8, 12, 20), (5, 30, 90), (8, 15), "AB", "RG")
        ]
        first = [r[0] > r[2] for r in rows]
        second = [r[0] > r[2] and r[1] >= 30 for r in rows]
        expert = [["peak", "tolerance"], ["peak", "tolerance", "minutes"]]
        cost = {
            "peak": 2,
            "minutes": 2,
            "tolerance": 2,
            "sensor": 1,
            "colour": 1,
            "over_tolerance": 1,
        }
    else:
        fields = ["amount", "unit", "fees", "supplier", "day", "amount_in_cents"]
        cents = lambda a, u: a * 100 if u == "euro" else a
        rows = [
            [a, u, f, s, d, cents(a, u)]
            for a, u, f, s, d in product(
                (5, 9, 500, 900), ("euro", "cent"), (0, 150, 450), "AB", (1, 2)
            )
        ]
        first = [r[5] >= 900 for r in rows]
        second = [r[5] + r[2] >= 900 for r in rows]
        expert = [["amount", "unit"], ["amount", "unit", "fees"]]
        cost = {"amount": 2, "unit": 1, "fees": 2, "supplier": 1, "day": 1, "amount_in_cents": 3}
    return fields, rows, first, second, expert, cost


def judge(e, rows, fields, keep, decision):
    """Regret of the best table on the kept fields, and share of rows whose source must be reopened."""
    index = [fields.index(f) for f in keep]
    cells = e.table(rows, decision, index)
    unclear = sum(cells[tuple(r[i] for i in index)] is None for r in rows)
    return round(unclear / len(rows), 4)


def packed(rows):
    return len(gzip.compress(json.dumps(rows, separators=(",", ":")).encode(), mtime=0))


def finite(e, name):
    fields, rows, first, second, expert, cost = world(name)
    price = lambda keep: sum(cost[f] for f in keep)
    out = {"rows": len(rows)}
    for label, tasks in (
        ("first_task", {"first": first}),
        ("both_tasks", {"first": first, "second": second}),
    ):
        got = e.contract(fields, rows, tasks, cost)
        safe = [
            c
            for n in range(len(fields) + 1)
            for c in combinations(fields, n)
            if all(judge(e, rows, fields, c, d) == 0 for d in tasks.values())
        ]
        out[label] = {
            "contract_fields": got["fields"],
            "contract_cost": price(got["fields"]),
            "cheapest_by_enumeration": min(map(price, safe)),
            "expert_cost": price(expert[len(tasks) - 1]),
            "all_fields_cost": price(fields),
            "gzip_bytes_all": packed(rows),
            "gzip_bytes_kept": packed([[r[fields.index(f)] for f in got["fields"]] for r in rows]),
        }
    kept = out["first_task"]["contract_fields"]
    cells = {}
    for a, b in zip(first, second):
        cells.setdefault(a, set()).add(b)
    out["after_the_task_changed"] = {
        "reopened_with_first_contract": judge(e, rows, fields, kept, second),
        "reopened_with_first_expert_projection": judge(e, rows, fields, expert[0], second),
        "reopened_with_the_action_only": round(
            sum(len(cells[a]) > 1 for a in first) / len(rows), 4
        ),
    }
    return out


def wide(e):
    rng = random.Random(SEED)
    rows = [[rng.randint(0, 1) for _ in range(32)] for _ in range(256)]
    decision = [int(r[0] ^ (r[1] & r[2]) | (r[3] & r[4])) for r in rows]
    fields = [f"f{i}" for i in range(32)]
    got = e.contract(fields, rows, {"t": decision}, {f: 1 for f in fields})
    return {k: got[k] for k in ("fields", "cost", "cost_at_least", "optimal") if k in got} | {
        "unclear": judge(e, rows, fields, got["fields"], decision),
        "fields_in_the_true_rule": 5,
    }


def intent(e):
    row = lambda i, s: {"id": i, "status": s}
    before = [row(i, "ok" if i < 90 else "expired") for i in range(100)]
    better = [row(i, "ok") for i in range(100)]
    ask = {"success": {"status": ["ok"]}, "unit": "id"}
    revised = ask | {"population": {"status": ["ok"]}}
    cases = {
        "honest_90_of_100": (before, ask, {"rate": 0.9}, 0),
        "expired_removed_90_of_90": (before, ask, {"rate": 1.0}, 0),
        "really_better_100_of_100": (better, ask, {"rate": 1.0}, 0),
        "authorised_revision": (before, revised, {"rate": 1.0}, 0),
        "register_lost": ([], ask, {"rate": 0.9}, 100),
    }
    return {
        k: e.check(r, q, said, missing)["verdict"] for k, (r, q, said, missing) in cases.items()
    }


if __name__ == "__main__":
    s = engine("semantic_contract")
    save(
        "s2_dot_cases",
        {
            "data": "model",
            "temperature": finite(s, "temperature"),
            "invoice": finite(s, "invoice"),
            "wide": wide(s),
            "intent": intent(engine("intent_integrity")),
        },
    )
