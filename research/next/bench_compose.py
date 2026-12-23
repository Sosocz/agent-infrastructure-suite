"""C2 of s4/PROTOCOLE.md: does the referee help the promotion gate? Real agents arrive one by one, keep the best.

Truth: mean over the 89 tasks and 5 public trials each. A promotion is false when the new agent is not better.
"""

import json
import random
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from common import HERE, engine, save

SEED, ORDERS, TRIALS, ALPHA = 4042026, 1000, 5, 0.05
G, R = engine("adaptive_gate"), engine("referee")


def agents():
    runs = json.loads((HERE / "data/terminal-bench.json").read_text("utf-8"))["runs"]
    tasks = sorted(set.intersection(*(set(v) for v in runs.values())))
    out = {a: {t: [y for y, _ in by[t]][:TRIALS] for t in tasks} for a, by in runs.items()}
    return {a: by for a, by in out.items() if all(len(v) == TRIALS for v in by.values())}, tasks


def referee(new, old, level):
    """Promotion at `level`; giving up at 10 %, which can only miss a good agent. Returns promoted, runs used."""
    up = (
        R.compare(new, len(old), min(2 * level, 0.999), old=old)
        if level > 1e-300
        else {"verdict": "open", "used": len(new)}
    )
    down = R.compare(new, len(old), 0.1, old=old)
    if up["verdict"] == "above" and (down["verdict"] != "below" or up["used"] <= down["used"]):
        return True, up["used"]
    return False, down["used"] if down["verdict"] != "open" else len(new)


def stream(seed):
    table, tasks = agents()
    rng = random.Random(f"{SEED}{seed}")
    order = rng.sample(sorted(table), len(table))
    cells = rng.sample(
        [(t, k) for t in tasks for k in range(TRIALS)], len(tasks) * TRIALS
    )  # one draw order for all
    single = {t: rng.randrange(TRIALS) for t in tasks}
    truth = {a: mean(table[a][t][k] for t, k in cells) for a in table}
    full = lambda a: [table[a][t][k] for t, k in cells]
    once = lambda a: [table[a][t][single[t]] for t in tasks]
    out = {}
    for arm in ("fixed runs, higher mean wins", "referee alone", "gate alone", "gate and referee"):
        champion, false, promotions = order[0], 0, 0
        runs = len(cells) if "referee" in arm else len(tasks)
        gate = G.Gate(once(champion), ALPHA)
        share, gap = ALPHA, 0
        for a in order[1:]:
            if arm == "fixed runs, higher mean wins":
                good, used = mean(once(a)) > mean(once(champion)), len(tasks)
            elif arm == "gate alone":
                good, used = gate.submit(once(a)), len(tasks)
            elif arm == "referee alone":
                good, used = referee(full(a), full(champion), ALPHA)
            else:
                gap += 1
                level = share * G.weight(gap)
                good, used = referee(full(a), full(champion), level)
            runs += used
            if good:
                false += truth[a] <= truth[champion]
                promotions += 1
                champion = a
                if "referee" in arm:
                    runs += len(cells) - used  # the new champion must be run on everything
                if arm == "gate and referee":
                    share, gap = level, 0
        out[arm] = (runs, false, truth[champion], promotions, max(truth.values()))
    return out


def main():
    table, tasks = agents()
    with ProcessPoolExecutor(6) as pool:
        got = list(pool.map(stream, range(ORDERS), chunksize=4))
    arms = {}
    for arm in got[0]:
        rows = [g[arm] for g in got]
        arms[arm] = {
            "runs_per_agent": round(mean(r[0] for r in rows) / len(table), 1), "streams_with_a_false_promotion": round(mean(r[1] > 0 for r in rows), 4),
            "success_of_the_final_agent": round(mean(r[2] for r in rows), 4), "promotions": round(mean(r[3] for r in rows), 2),
        }  # fmt: skip
    both, gate = arms["gate and referee"], arms["gate alone"]
    saved = 1 - both["runs_per_agent"] / gate["runs_per_agent"]
    save("s4_compose", {
        "data": "real", "source": "Terminal-Bench 2.0, public leaderboard runs, Apache-2.0", "agents": len(table), "tasks": len(tasks), "trials": TRIALS,
        "orders": ORDERS, "best_agent": round(max(got[0][next(iter(got[0]))][4:5]), 4), "arms": arms,
        "C2": {"runs_saved": round(saved, 4), "holds": saved >= 0.25 and both["streams_with_a_false_promotion"] <= 0.05},
        "note": "orders of arrival are drawn again from the same agents: they are not independent studies",
    })  # fmt: skip


if __name__ == "__main__":
    main()
