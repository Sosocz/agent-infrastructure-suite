"""T57. Compare deterministic schedules and a one-second CP-SAT run, all in process."""

import json
from functools import partial
from time import perf_counter_ns, process_time_ns

import ortools

from backend.engines.topology import analytical_bounds, best_hint, earliest_finish, solve
from research.v2.topology_bench import instance


def valid(tasks, slots, d, budget, fee, last):
    assert slots.keys() == tasks.keys()
    assert sum(tasks[k]["options"][v["agent"]]["cost"] for k, v in slots.items()) == fee <= budget
    assert max(v["end"] for v in slots.values()) == last <= d
    occupied = set()
    for k, v in slots.items():
        assert (
            0 <= v["start"] and v["end"] - v["start"] == tasks[k]["options"][v["agent"]]["duration"]
        )
        assert all(slots[p]["end"] <= v["start"] for p in tasks[k]["parents"])
        for t in range(v["start"], v["end"]):
            assert (v["agent"], t) not in occupied
            occupied.add((v["agent"], t))


def run():
    output = []
    for n, workers, d in [(8, 2, 70), (20, 4, 50), (48, 6, 38), (96, 8, 36), (128, 8, 50)]:
        tasks = instance(n, workers)
        budget = n * 24
        lower = analytical_bounds(tasks, d)
        row = {
            "n": n,
            "agents": workers,
            "deadline": d,
            "budget": budget,
            "minimum_cost_sum": sum(
                min(v["cost"] for v in t["options"].values()) for t in tasks.values()
            ),
            "lower": lower,
            "solver": [],
        }
        for label, fn in [
            ("earliest", partial(earliest_finish, tasks)),
            ("portfolio", partial(best_hint, tasks, d, budget)),
        ]:
            before = perf_counter_ns()
            candidate = fn()
            elapsed = (perf_counter_ns() - before) / 1e6
            if candidate and candidate[1] <= budget and candidate[2] <= d:
                valid(tasks, candidate[0], d, budget, *candidate[1:3])
                row[label] = {"cost": candidate[1], "end": candidate[2], "ms": elapsed}
            else:
                row[label] = None
        for _ in range(3):
            start, cpu = perf_counter_ns(), process_time_ns()
            r = solve(tasks, d, budget)
            wall_ms, cpu_ms = (perf_counter_ns() - start) / 1e6, (process_time_ns() - cpu) / 1e6
            if r["schedule"]:
                valid(tasks, r["schedule"], d, budget, r["total_cost"], r["makespan"])
                assert lower["objective"] <= r["objective_bound"] <= r["objective"]
                if row["portfolio"]:
                    assert (r["total_cost"], r["makespan"]) <= (candidate[1], candidate[2])
            row["solver"].append(
                {
                    k: r[k]
                    for k in (
                        "status",
                        "solver_status",
                        "solution_source",
                        "total_cost",
                        "makespan",
                        "objective_bound",
                        "relative_gap",
                    )
                }
                | {"wall_ms": wall_ms, "cpu_ms": cpu_ms}
            )
        output.append(row)
    return {"ortools": ortools.__version__, "results": output}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
