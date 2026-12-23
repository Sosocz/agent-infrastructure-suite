"""Section J of s3/PROTOCOLE.md. Outcomes of real agents, drawn again; the split between teams is ours.

python bench_evidence.py
"""

import math
import random
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from common import engine, outcomes, save

E, SEED, ALPHA, TEAMS, SIZE, SHARED, DRAWS = engine("evidence"), 730017, 0.05, 6, 40, 13, 400


def pools():
    """Mean score of each task, for the real agents on the telecom tasks."""
    out = {}
    for name, run in outcomes().items():
        if name.endswith(("_telecom_default", "_telecom_base")):
            out[name.split("_")[0]] = [
                mean(int(c) for c in t if c in "01") for t in run["truth"] if set(t) & {"0", "1"}
            ]
    return out


def z(values, bar):
    m = mean(values)
    spread = math.sqrt(max(1e-9, mean((v - m) ** 2 for v in values)) / len(values))
    return (m - bar) / spread > 1.6449


def one(args):
    pool, bar, seed = args
    rng = random.Random(f"{SEED}{seed}{bar}")
    seen, receipts, n, said = {}, [], 0, {}
    mine, single, alone = [], False, 1.0
    for team in range(TEAMS):
        fresh = SIZE if team == 0 else SIZE - SHARED
        old = [] if team == 0 else rng.sample(mine, SHARED)
        new = list(range(n, n + fresh))
        n += fresh
        for i in new:
            seen[i] = rng.choice(pool)
        mine = old + new
        rng.shuffle(mine)
        values = [seen[i] for i in mine]
        receipts.append(
            {
                "claim": "above the bar",
                "by": f"team {team}",
                "tasks": [str(i) for i in mine],
                "e": E.betting(values, bar),
            }
        )
        got = E.combine(receipts, ALPHA)
        single = single or z(values, bar)
        # added after the first reading, exploratory: the fingerprints of earlier receipts tell which tasks to leave out
        alone *= E.betting([seen[i] for i in new], bar)
        for rule, proven in (
            ("evidence", got["proven"]),
            ("evidence_on_new_tasks_only_exploratory", alone >= 1 / ALPHA),
            ("product_ignoring_shared_tasks", got["product_if_overlap_were_ignored"] >= 1 / ALPHA),
            ("test_redone_on_all_data_at_each_arrival", z(list(seen.values()), bar)),
            ("one_team_is_enough", single),
            ("one_e_value_on_all_data", E.betting(list(seen.values()), bar) >= 1 / ALPHA),
        ):
            if proven and rule not in said:
                said[rule] = team + 1
    return said


if __name__ == "__main__":
    jobs = {}
    for name, pool in pools().items():
        m = mean(pool)
        jobs[name, "at the bar"] = [(pool, m, s) for s in range(DRAWS)]
        if m > 0.12:
            jobs[name, "10 points above"] = [(pool, m - 0.1, s) for s in range(DRAWS)]
    rules = (
        "evidence",
        "evidence_on_new_tasks_only_exploratory",
        "product_ignoring_shared_tasks",
        "one_e_value_on_all_data",
        "test_redone_on_all_data_at_each_arrival",
        "one_team_is_enough",
    )
    out = {}
    with ProcessPoolExecutor(5) as p:
        for case in ("at the bar", "10 points above"):
            rows = {n: list(p.map(one, j, chunksize=20)) for (n, c), j in jobs.items() if c == case}
            out[case] = {
                r: {
                    "proven": round(mean(r in x for v in rows.values() for x in v), 4),
                    "most_for_one_agent": round(
                        max(mean(r in x for x in v) for v in rows.values()), 4
                    ),
                    "teams_needed": round(
                        mean(x[r] for v in rows.values() for x in v if r in x), 2
                    ),
                }
                for r in rules
            }
    save("s3_evidence", {
        "data": "real", "agents": len(pools()), "draws_per_agent": DRAWS, "teams_at_most": TEAMS, "tasks_per_team": SIZE,
        "tasks_shared_with_the_previous_team": SHARED, "false_proof": out["at the bar"], "true_gain_of_10_points": out["10 points above"],
        "note": "one_e_value_on_all_data needs everyone to share raw outcomes: it is what a single organisation could do",
    })  # fmt: skip
