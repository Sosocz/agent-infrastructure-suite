"""Bounded flexible job shop. Only declared alternatives and dependencies are modeled."""

import json
from collections import defaultdict
from graphlib import TopologicalSorter
from hashlib import sha256
from itertools import product
from math import floor, prod


def minimum_gate_cut(graph, sources, effects, capacities):
    """Finite weighted vertex separator. None denotes an unguarded path."""
    from ortools.graph.python import max_flow

    nodes = list(TopologicalSorter(graph).static_order())
    index = {k: 2 * i for i, k in enumerate(nodes)}
    start, end = 2 * len(nodes), 2 * len(nodes) + 1
    inf = sum(capacities.values()) + 1
    flow = max_flow.SimpleMaxFlow()
    for k in nodes:
        i = index[k]
        flow.add_arc_with_capacity(i, i + 1, capacities.get(k, inf))
        for p in graph[k]:
            flow.add_arc_with_capacity(index[p] + 1, i, inf)
        if k in sources:
            flow.add_arc_with_capacity(start, i, inf)
        if k in effects:
            flow.add_arc_with_capacity(i + 1, end, inf)
    if flow.solve(start, end) != flow.OPTIMAL:
        raise RuntimeError("flow solver failed")
    if flow.optimal_flow() >= inf:
        return None
    left = set(flow.get_source_side_min_cut())
    return {k for k in capacities if index[k] in left and index[k] + 1 not in left}


def fixed_risk(graph, sources, effects, risks):
    """Worst open-path probability on a fixed DAG from compatible marginal upper bounds."""
    if (
        not isinstance(graph, dict)
        or not graph
        or len(graph) > 2048
        or any(
            not _id(k)
            or not isinstance(ps, list)
            or not all(_id(p) and p in graph for p in ps)
            or len(ps) != len(set(ps))
            for k, ps in graph.items()
        )
        or sum(map(len, graph.values())) > 32768
    ):
        raise ValueError("invalid graph")
    if (
        not isinstance(risks, dict)
        or any(
            not isinstance(group, (list, tuple, set, frozenset))
            or not group
            or not all(_id(k) for k in group)
            for group in (sources, effects)
        )
        or not (set(sources) | set(effects) | risks.keys()) <= graph.keys()
    ):
        raise ValueError("invalid endpoints")
    if not all(_integer(r, 0, 1_000_000) for r in risks.values()):
        raise ValueError("invalid marginal ppm")
    sources, effects = set(sources), set(effects)
    cut = minimum_gate_cut(graph, sources, effects, risks)
    raw = None if cut is None else sum(risks[k] for k in cut)
    scope = [
        sorted((k, sorted(ps)) for k, ps in graph.items()),
        sorted(sources),
        sorted(effects),
        sorted(risks.items()),
    ]
    return {
        "model": "fixed_dag_arbitrary_dependence_v1",
        "assumptions": [
            "one_binary_failure_per_gate",
            "same_trace_population",
            "marginal_upper_bounds",
            "uncontrolled_vertices_open",
            "complete_paths_to_effect",
        ],
        "revision": sha256(json.dumps(scope, separators=(",", ":")).encode()).hexdigest(),
        "status": "unguarded_path" if cut is None else "optimal",
        "unit": "ppm",
        "worst_open_path_ppm": 1_000_000 if raw is None else min(1_000_000, raw),
        "cut": None if cut is None else sorted(cut),
        "cut_capacity_ppm": raw,
    }


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _id(name):
    return (
        type(name) is str and 0 < len(name) <= 128 and name.isprintable() and name == name.strip()
    )


def validate(tasks, deadline, budget):
    if not _integer(deadline, 1, 1_000_000) or not _integer(budget, 0, 1_000_000_000):
        raise ValueError("invalid_limits")
    if type(tasks) is not dict or not 1 <= len(tasks) <= 128:
        raise ValueError("invalid_tasks")
    count = 0
    for name, row in tasks.items():
        if not _id(name) or type(row) is not dict or set(row) != {"parents", "options"}:
            raise ValueError("invalid_task")
        parents, options = row["parents"], row["options"]
        if (
            type(parents) is not list
            or len(parents) > 128
            or not all(_id(p) and p in tasks for p in parents)
            or len(set(parents)) != len(parents)
        ):
            raise ValueError("invalid_parents")
        if type(options) is not dict or not 1 <= len(options) <= 64:
            raise ValueError("invalid_options")
        count += len(options)
        if count > 1024:
            raise ValueError("too_many_options")
        for agent, opt in options.items():
            if (
                not _id(agent)
                or type(opt) is not dict
                or set(opt) != {"duration", "cost"}
                or not _integer(opt["duration"], 1, 1_000_000)
                or not _integer(opt["cost"], 0, 1_000_000_000)
            ):
                raise ValueError("invalid_option")
    TopologicalSorter({k: v["parents"] for k, v in tasks.items()}).prepare()


def earliest_finish(tasks):
    """Append each job after all parents and the last assignment on its chosen agent."""
    schedule, ready = {}, {}
    total = 0
    parents = {k: sorted(tasks[k]["parents"]) for k in sorted(tasks)}
    for name in TopologicalSorter(parents).static_order():
        after = max((schedule[p]["end"] for p in parents[name]), default=0)
        end, fee, agent = min(
            (max(after, ready.get(a, 0)) + opt["duration"], opt["cost"], a)
            for a, opt in tasks[name]["options"].items()
        )
        start = end - tasks[name]["options"][agent]["duration"]
        schedule[name] = {"start": start, "end": end, "agent": agent}
        ready[agent] = end
        total += fee
    return schedule, total, max(ready.values())


def _tails(tasks):
    """Length of a longest remaining path using each job's shortest option."""
    graph = {k: row["parents"] for k, row in tasks.items()}
    tails = dict.fromkeys(tasks, 0)
    for name in reversed(list(TopologicalSorter(graph).static_order())):
        tails[name] += min(opt["duration"] for opt in tasks[name]["options"].values())
        for parent in graph[name]:
            tails[parent] = max(tails[parent], tails[name])
    return tails


def analytical_bounds(tasks, deadline):
    """Bound time by eligible groups and cost by pooled capacity. Price in sixteenths."""
    rows = [list(row["options"].values()) for row in tasks.values()]
    work = defaultdict(int)
    for row in tasks.values():
        options = row["options"]
        work[frozenset(options)] += min(o["duration"] for o in options.values())
    agents = frozenset().union(*work)
    duration = max(_tails(tasks).values())
    # Jobs restricted to a group G consume at least their shortest durations
    # within G. Test only distinct eligibility sets and the full pool, not 2^n.
    for group in work.keys() | {agents}:
        load = sum(time for eligible, time in work.items() if eligible <= group)
        duration = max(duration, (load + len(group) - 1) // len(group))
    capacity = len(agents) * deadline
    low, high = 0, 16 * max(o["cost"] for row in rows for o in row)
    best = price = 0
    while low <= high:
        p = (low + high) // 2
        numerator, load = -p * capacity, 0
        for row in rows:
            fee, time = min((16 * o["cost"] + p * o["duration"], o["duration"]) for o in row)
            numerator += fee
            load += time
        if numerator > best:
            best, price = numerator, p
        if load > capacity:
            low = p + 1
        else:
            high = p - 1
    cost = (best + 15) // 16
    return {
        "cost": cost,
        "duration": duration,
        "price_sixteenths": price,
        "objective": cost * (deadline + 1) + duration,
    }


def best_hint(tasks, deadline, budget):
    """Keep the original witness, then try cost-aware list schedules in critical-path order."""
    slots, fee, end = earliest_finish(tasks)
    best = (slots, fee, end, "earliest_finish") if fee <= budget and end <= deadline else None
    tails = _tails(tasks)
    order = sorted(tasks, key=lambda k: (-tails[k], k))
    for weight in (0, 1, 4, 16, 64, 256, 1024):
        ready, slots, fee = {}, {}, 0
        for name in order:
            row = tasks[name]
            after = max((slots[p]["end"] for p in row["parents"]), default=0)
            choices = []
            for a, opt in row["options"].items():
                start = max(after, ready.get(a, 0))
                end = start + opt["duration"]
                if end <= deadline:
                    choices.append((16 * opt["cost"] + weight * end, end, opt["cost"], a, start))
            if not choices:
                break
            _, end, cost, agent, start = min(choices)
            fee += cost
            if fee > budget:
                break
            ready[agent] = end
            slots[name] = {"agent": agent, "start": start, "end": end}
        else:
            finish = max(ready.values())
            if best is None or (fee, finish) < best[1:3]:
                best = (slots, fee, finish, "cost_aware")
    return best


def solve(tasks, deadline, budget, *, seconds=1.0, use_hint=True):
    """Minimize declared integer cost, breaking ties by makespan. One slot per agent."""
    validate(tasks, deadline, budget)
    if type(seconds) not in (int, float) or not 0 < seconds <= 10:
        raise ValueError("invalid_time_limit")
    bounds = analytical_bounds(tasks, deadline)
    result = {
        "status": "unknown",
        "solver_status": "unknown",
        "solution_source": None,
        "analytical_bounds": bounds
        if bounds["cost"] <= budget and bounds["duration"] <= deadline
        else None,
        "schedule": None,
        "total_cost": None,
        "makespan": None,
        "objective": None,
        "objective_bound": None,
        "relative_gap": None,
        "probabilities": None,
        "assumptions": {
            "durations": "declared",
            "costs": "declared_estimates",
            "constraints": "deterministic",
            "objective": "min_cost_then_makespan",
            "agent_capacity": 1,
            "preemption": False,
        },
    }
    # For independent tasks, agent loads determine the makespan of an assignment.
    # Bound enumeration work; short solver budgets keep the existing timeout path.
    if (
        seconds >= 0.01
        and len(tasks) <= 4
        and not any(row["parents"] for row in tasks.values())
        and prod(len(row["options"]) for row in tasks.values()) <= 64
    ):
        names = sorted(tasks)
        best = None
        for assignment in product(*(sorted(tasks[name]["options"]) for name in names)):
            loads = defaultdict(int)
            total = 0
            slots = {}
            for name, agent in zip(names, assignment, strict=True):
                option = tasks[name]["options"][agent]
                start = loads[agent]
                loads[agent] += option["duration"]
                total += option["cost"]
                slots[name] = {"agent": agent, "start": start, "end": loads[agent]}
            end = max(loads.values())
            if total <= budget and end <= deadline and (best is None or (total, end) < best[:2]):
                best = total, end, slots
        if best is None:
            return result | {"status": "infeasible", "solver_status": "infeasible"}
        total, end, slots = best
        objective = total * (deadline + 1) + end
        return result | {
            "status": "optimal",
            "solver_status": "optimal",
            "solution_source": "assignment_enumeration",
            "schedule": slots,
            "total_cost": total,
            "makespan": end,
            "objective": objective,
            "objective_bound": objective,
            "relative_gap": 0.0,
        }

    from ortools.sat.python import cp_model

    model = cp_model.CpModel()
    starts, ends, choices = {}, {}, {}
    intervals = defaultdict(list)
    costs = []
    for i, name in enumerate(sorted(tasks)):
        starts[name] = model.new_int_var(0, deadline, f"s{i}")
        ends[name] = model.new_int_var(0, deadline, f"e{i}")
        choices[name] = {}
        for j, (agent, option) in enumerate(sorted(tasks[name]["options"].items())):
            selected = model.new_bool_var(f"x{i}_{j}")
            choices[name][agent] = selected
            costs.append(option["cost"] * selected)
            intervals[agent].append(
                model.new_optional_interval_var(
                    starts[name], option["duration"], ends[name], selected, f"i{i}_{j}"
                )
            )
        model.add_exactly_one(list(choices[name].values()))
    for jobs in intervals.values():
        model.add_no_overlap(jobs)
    for name, row in tasks.items():
        for parent in row["parents"]:
            model.add(ends[parent] <= starts[name])
    cost = model.new_int_var(0, budget, "cost")
    model.add(cost == sum(costs))
    finish = model.new_int_var(0, deadline, "makespan")
    model.add_max_equality(finish, list(ends.values()))
    model.minimize(cost * (deadline + 1) + finish)
    model.add(cost >= bounds["cost"])
    model.add(finish >= bounds["duration"])
    hint = best_hint(tasks, deadline, budget) if use_hint else None
    if hint:
        candidate, fee, last, source = hint
        # A known feasible schedule bounds the optimum even if presolve discards hints.
        model.add(cost * (deadline + 1) + finish <= fee * (deadline + 1) + last)
        for name, slot in candidate.items():
            model.add_hint(starts[name], slot["start"])
            model.add_hint(ends[name], slot["end"])
            for agent, var in choices[name].items():
                model.add_hint(var, int(agent == slot["agent"]))
        model.add_hint(cost, fee)
        model.add_hint(finish, last)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 39
    status = solver.solve(model)
    if status == cp_model.MODEL_INVALID:
        raise ValueError("invalid_model")
    result["status"] = result["solver_status"] = solver.status_name(status).lower()
    if status == cp_model.UNKNOWN and hint:
        objective = fee * (deadline + 1) + last
        bound = bounds["objective"]
        return result | {
            "status": "feasible",
            "solution_source": source,
            "schedule": candidate,
            "total_cost": fee,
            "makespan": last,
            "objective": objective,
            "objective_bound": bound,
            "relative_gap": (objective - bound) / objective,
        }
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return result
    objective = solver.value(cost) * (deadline + 1) + solver.value(finish)
    bound = max(bounds["objective"], floor(solver.best_objective_bound))
    schedule = {
        name: {
            "agent": next(a for a, var in options.items() if solver.value(var)),
            "start": solver.value(starts[name]),
            "end": solver.value(ends[name]),
        }
        for name, options in choices.items()
    }
    return result | {
        "solution_source": "cp_sat",
        "schedule": schedule,
        "total_cost": solver.value(cost),
        "makespan": solver.value(finish),
        "objective": objective,
        "objective_bound": bound,
        "relative_gap": (objective - bound) / objective,
    }


def pareto(tasks, deadline, budget, *, seconds=1.0, max_points=32):
    """Enumerate efficient schedules by tightening the integer finish bound."""
    from time import monotonic

    validate(tasks, deadline, budget)
    if (
        type(seconds) not in (int, float)
        or not 0 < seconds <= 10
        or not _integer(max_points, 1, 128)
    ):
        raise ValueError("invalid_limits")
    stop = monotonic() + seconds
    points = []
    reason = "point_limit"
    while len(points) < max_points:
        remaining = stop - monotonic()
        if remaining <= 0:
            reason = "time_limit"
            break
        result = solve(tasks, deadline, budget, seconds=remaining)
        if result["status"] == "infeasible":
            reason = "complete"
            break
        if result["schedule"] is not None:
            points.append(result | {"deadline": deadline})
        if result["status"] != "optimal":
            reason = result["status"]
            break
        # The optimal lexicographic pair dominates every slower feasible point.
        deadline = result["makespan"] - 1
        if not deadline:
            reason = "complete"
            break
    return {"points": points, "complete": reason == "complete", "stop": reason}


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Evaluate a fixed architecture using marginal ppm bounds"
    )
    parser.add_argument(
        "architecture", type=Path, help="JSON with graph, sources, effects and risks"
    )
    args = parser.parse_args()
    try:
        result = fixed_risk(**json.loads(args.architecture.read_text(encoding="utf-8-sig")))
    except (TypeError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, sort_keys=True))
