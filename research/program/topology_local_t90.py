"""Local cooperative execution benchmark with frozen measured option durations."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import median
from threading import Barrier, Event
from time import perf_counter

from backend.engines.topology import best_hint, earliest_finish, solve

WORKERS = {"a": (2 * 1024 * 1024, 3), "b": (64 * 1024, 2), "c": (2048, 1)}


def work(data, rounds, chunk):
    # Same computation for all worker implementations. Only hashing update
    # granularity differs. The repeated hash workload is synthetic, fixed and local.
    view = memoryview(data)
    result = None
    for _ in range(rounds):
        h = sha256()
        for offset in range(0, len(data), chunk):
            h.update(view[offset : offset + chunk])
        result = h.hexdigest()
    return result


def execute(schedule, graph, inputs, rounds, expected):
    agents = sorted({v["agent"] for v in schedule.values()})
    done = {k: Event() for k in graph}
    clock = {}
    barrier = Barrier(len(agents), action=lambda: clock.update(start=perf_counter()))

    def worker(agent):
        jobs = sorted(
            (name for name, slot in schedule.items() if slot["agent"] == agent),
            key=lambda j: schedule[j]["start"],
        )
        barrier.wait(timeout=10)
        measured = []
        for name in jobs:
            for parent in graph[name]:
                if not done[parent].wait(timeout=10):
                    raise RuntimeError("dependency_timeout")
            start = perf_counter()
            result = work(inputs[name], rounds[name], WORKERS[agent][0])
            stop = perf_counter()
            if result != expected[name]:
                raise RuntimeError("wrong_work_result")
            measured.append(
                {
                    "task": name,
                    "agent": agent,
                    "start_ms": 1000 * (start - clock["start"]),
                    "end_ms": 1000 * (stop - clock["start"]),
                    "duration_ms": 1000 * (stop - start),
                }
            )
            done[name].set()
        return measured

    with ThreadPoolExecutor(len(agents)) as pool:
        events = [event for rows in pool.map(worker, agents) for event in rows]
    return {
        "makespan_ms": max(e["end_ms"] for e in events),
        "events": events,
        "verified": len(events) == len(graph),
    }


def main():
    graph = {
        "a": [],
        "b": [],
        "c": ["a"],
        "d": ["a"],
        "e": ["b"],
        "f": ["c", "d"],
        "g": ["e"],
        "h": ["f", "g"],
    }
    rounds = {k: 4 + i % 5 for i, k in enumerate(graph)}
    inputs = {k: bytes([i]) * 2 * 1024 * 1024 for i, k in enumerate(graph)}
    expected = {k: sha256(data).hexdigest() for k, data in inputs.items()}
    tasks = {}
    calibration = {}
    for name, parents in graph.items():
        tasks[name] = {"parents": parents, "options": {}}
        calibration[name] = {}
        for agent, (chunk, rate) in WORKERS.items():
            samples = []
            for i in range(7):
                t = perf_counter()
                got = work(inputs[name], rounds[name], chunk)
                elapsed = 1000 * (perf_counter() - t)
                assert got == expected[name]
                if i >= 2:
                    samples.append(elapsed)
            calibration[name][agent] = samples
            tasks[name]["options"][agent] = {
                "duration": max(1, ceil(median(samples))),
                "cost": rounds[name] * rate,
            }
    _, _, quick = earliest_finish(tasks)
    deadline = ceil(quick * 1.35)
    budget = sum(max(o["cost"] for o in row["options"].values()) for row in tasks.values())
    optimal = solve(tasks, deadline, budget, seconds=1.0)
    hinted = best_hint(tasks, deadline, budget)
    assert optimal["status"] in ("optimal", "feasible") and hinted is not None
    plans = {
        "cp_sat": {
            "schedule": optimal["schedule"],
            "declared_cost": optimal["total_cost"],
            "declared_makespan": optimal["makespan"],
            "status": optimal["status"],
        },
        "classical_hint": {
            "schedule": hinted[0],
            "declared_cost": hinted[1],
            "declared_makespan": hinted[2],
            "status": hinted[3],
        },
    }
    trials = {k: [] for k in plans}
    for i in range(12):
        for name in list(plans) if i % 2 == 0 else list(reversed(plans)):
            event = execute(plans[name]["schedule"], graph, inputs, rounds, expected)
            if i >= 2:
                trials[name].append(event)
    stats = {}
    for k, events in trials.items():
        stats[k] = {
            "verified_runs": sum(e["verified"] for e in events),
            "deadline_met": sum(e["makespan_ms"] <= deadline for e in events),
            "median_observed_ms": median(e["makespan_ms"] for e in events),
            "declared_cost": plans[k]["declared_cost"],
            "declared_makespan_ms": plans[k]["declared_makespan"],
        }
    output = Path(__file__).with_name("results") / "topology-local-t90.json"
    output.write_text(
        json.dumps(
            {
                "scope": "synthetic local SHA-256 work, abstract costs, no external expense or actual AI execution",
                "task_model": tasks,
                "deadline_ms": deadline,
                "budget": budget,
                "calibration_ms": calibration,
                "plans": plans,
                "warmup_pairs": 2,
                "timed_pairs": 10,
                "trials": trials,
                "summary": stats,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print("deadline", deadline, "summary", stats)


def followup():
    """New execution repeats on the first run's frozen model and deadline."""
    root = Path(__file__).with_name("results")
    first = json.loads((root / "topology-local-t90.json").read_text(encoding="utf-8"))
    tasks = first["task_model"]
    graph = {k: v["parents"] for k, v in tasks.items()}
    rounds = {k: 4 + i % 5 for i, k in enumerate(graph)}
    inputs = {k: bytes([i]) * 2 * 1024 * 1024 for i, k in enumerate(graph)}
    expected = {k: sha256(data).hexdigest() for k, data in inputs.items()}
    deadline = first["deadline_ms"]
    # Post hoc policy motivated by the first experiment. Reuse its calibration,
    # reserve 15% of the deadline, then measure on new execution repeats.
    planned_deadline = deadline * 85 // 100
    solution = solve(tasks, planned_deadline, first["budget"], seconds=1.0)
    plans = dict(first["plans"])
    if solution["schedule"] is not None:
        plans["margin_cp"] = {
            "schedule": solution["schedule"],
            "declared_cost": solution["total_cost"],
            "declared_makespan": solution["makespan"],
            "status": solution["status"],
        }
    trials = {k: [] for k in plans}
    for i in range(12):
        for name in list(plans) if i % 2 == 0 else list(reversed(plans)):
            row = execute(plans[name]["schedule"], graph, inputs, rounds, expected)
            if i >= 2:
                trials[name].append(row)
    stats = {
        k: {
            "verified_runs": sum(e["verified"] for e in events),
            "deadline_met": sum(e["makespan_ms"] <= deadline for e in events),
            "median_observed_ms": median(e["makespan_ms"] for e in events),
            "declared_cost": plans[k]["declared_cost"],
            "declared_makespan_ms": plans[k]["declared_makespan"],
        }
        for k, events in trials.items()
    }
    print("actual deadline", deadline, "planning deadline", planned_deadline, "summary", stats)
    (root / "topology-local-t90-margin.json").write_text(
        json.dumps(
            {
                "scope": "post hoc 15% slack policy, new execution repeats, frozen original calibration",
                "actual_deadline_ms": deadline,
                "planning_deadline_ms": planned_deadline,
                "margin_solver_status": solution["status"],
                "plans": plans,
                "warmup_pairs": 2,
                "timed_pairs": 10,
                "trials": trials,
                "summary": stats,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    followup() if "--followup" in sys.argv else main()
