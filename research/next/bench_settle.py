"""Section 9 of s2/PROTOCOLE.md: stopping an evaluation, on recorded real agent runs."""

import random
from statistics import mean

from common import engine, outcomes, save

SEED, ORDERS, BUDGETS = 910023, 200, (0.25, 0.5, 1.0)


def replay(order, goal, budget, look_at_budget):
    """Unit items in [0, 1]: the engine's rule in closed form, checked against the engine in main()."""
    n, won = len(order), 0
    for used in range(budget + 1):
        left = n - used
        verdict = "reached" if won >= goal else "not_reached" if won + left < goal else "open"
        gain = min(left, budget - used) if look_at_budget else left
        if (
            verdict != "open"
            or not (won + gain >= goal or won + left - gain < goal)
            or used == budget
        ):
            return verdict, used
        won += order[used]


def study(questions, rng):
    out = {}
    for share in BUDGETS:
        for policy in ("random_order", "old_failures_first"):
            if policy == "old_failures_first" and questions[0][2] is None:
                continue
            rows = []
            for runs, goal, old in questions:
                budget = int(share * len(runs))
                for _ in range(ORDERS):
                    index = rng.sample(range(len(runs)), len(runs))
                    if policy == "old_failures_first":
                        index.sort(key=lambda i: old[i])
                    order = [runs[i] for i in index]
                    won, left = sum(order[:budget]), len(runs) - budget
                    full = (
                        "reached" if won >= goal else "not_reached" if won + left < goal else "open"
                    )
                    aware, plain = (
                        replay(order, goal, budget, True),
                        replay(order, goal, budget, False),
                    )
                    rows.append(
                        (
                            aware[0] == full,
                            1 - aware[1] / budget,
                            1 - plain[1] / budget,
                            full != "open",
                        )
                    )
            out[f"{int(100 * share)}%_{policy}"] = {
                "same_verdict": mean(r[0] for r in rows),
                "runs_saved": round(mean(r[1] for r in rows), 4),
                "runs_saved_ignoring_budget": round(mean(r[2] for r in rows), 4),
                "settled": round(mean(r[3] for r in rows), 4),
            }
    return out


def main():
    e, rng = engine("settle"), random.Random(SEED)
    groups = {}
    for name, run in outcomes().items():
        model, domain, setup = name.rsplit("_", 2)
        runs = "".join(run["truth"])
        if set(runs) <= {"0", "1"}:  # incomplete recordings are left out
            groups.setdefault((domain, "default" if setup == "base" else setup), {})[model] = [
                int(x) for x in runs
            ]
    bars, pairs = [], []
    for flat in groups.values():
        for m, runs in flat.items():
            bars += [(runs, -(-bar * len(runs) // 100), None) for bar in (50, 70, 80)]
            pairs += [
                (runs, sum(old) + 1, old)
                for k, old in flat.items()
                if k != m and len(old) == len(runs)
            ]
    checked = 0
    for runs, goal, _ in rng.sample(bars + pairs, 40):
        order, budget = rng.sample(runs, len(runs)), rng.randint(1, len(runs))
        verdict, used = replay(order, goal, budget, True)
        for t in {0, max(0, used - 1), used}:
            items = [{"low": x, "high": x} for x in order[:t]] + [{"low": 0, "high": 1}] * (
                len(runs) - t
            )
            got = e.settle(items, goal, budget - t)
            assert got["stop"] == (t == used) or used == budget
            assert t != used or got["verdict"] == verdict
            checked += 1
    save(
        "s2_settle",
        {
            "data": "real",
            "orders": ORDERS,
            "questions": {"fixed_bar": len(bars), "beats_the_old_version": len(pairs)},
            "engine_agrees": checked,
            "fixed_bar": study(bars, rng),
            "beats_the_old_version": study(pairs, rng),
        },
    )


if __name__ == "__main__":
    main()
