"""Independent counter-expertise of backend/engines/{independence,topology}.py (T39/T44, Codex2).

Run: uv run --offline --no-sync --with ortools==9.14.6206 python -m research.validation.engines_counter

Independence: random provenance DAGs. Roots recomputed by an independent depth-first search;
maximum packing of pairwise-disjoint root sets by brute force over all subsets. Checks:
lower <= true maximum <= upper; optimal=True implies lower == maximum; selected sets disjoint;
items with an unknown ancestor never selected; failed causes exclude every dependent item.

Topology: random small flexible job shops. Reference optimum by enumeration of every agent
assignment and every activity list with a serial schedule-generation scheme (which reaches an
optimal schedule for a regular objective such as makespan, Kolisch 1996). Lexicographic
objective (cost, then makespan) as documented. Checks: status optimal implies the same cost and
makespan as the reference; schedules respect precedence, durations, agent capacity, deadline
and budget; infeasible exactly when the reference finds nothing.
"""

import itertools
import json
import random
from pathlib import Path

from backend.engines import independence, topology


# -- independence -----------------------------------------------------------------------
def roots_dfs(graph, origins, node, seen=None):
    """Return (roots, complete) by plain recursion, without bitmasks."""
    if node in origins:
        return {origins[node]}, True
    parents = graph.get(node)
    if not parents:
        return set(), False
    roots, complete = set(), True
    for p in parents:
        r, c = roots_dfs(graph, origins, p)
        roots |= r
        complete &= c
    return roots, complete


def max_packing(sets):
    best = 0
    items = list(sets)
    for size in range(len(items), 0, -1):
        for group in itertools.combinations(items, size):
            chosen = [sets[g] for g in group]
            if sum(map(len, chosen)) == len(set().union(*chosen)):
                return size
    return best


def random_dag(rng, large=False):
    sources = [f"S{i}" for i in range(rng.randint(1, 8 if large else 6))]
    leaves = [f"o{i}" for i in range(rng.randint(8, 16) if large else rng.randint(1, 6))]
    origins = {leaf: rng.choice(sources) for leaf in leaves}
    nodes = [f"n{i}" for i in range(rng.randint(12, 24) if large else rng.randint(1, 12))]
    graph = {}
    for i, n in enumerate(nodes):
        pool = leaves + nodes[:i] + ["ghost"] * rng.choice([0, 0, 0, 1])
        k = rng.choice([0, 1, 1, 2, 2, 3])
        graph[n] = rng.sample(pool, min(k, len(pool)))
    most = len(nodes) + len(leaves)
    count = rng.randint(17, min(28, most)) if large else rng.randint(1, min(10, most))
    evidence = rng.sample(nodes + leaves, count)
    return graph, origins, evidence, sources


def check_independence(cases, seed, large=False):
    rng = random.Random(seed)
    stats = {"cases": cases, "violations": 0, "optimal_claims": 0, "proved_optimal_wrong": 0}
    for _ in range(cases):
        graph, origins, evidence, _ = random_dag(rng, large)
        used = sorted(set(origins.values()))
        failed = rng.sample(used, rng.randint(0, 1))
        out = independence.analyze(graph, origins, evidence, failed)
        info = {e: roots_dfs(graph, origins, e) for e in evidence}
        eligible = {
            e: frozenset(r) for e, (r, c) in info.items() if c and r and not (r & set(failed))
        }
        affected = sorted(e for e, (r, _) in info.items() if r & set(failed))
        unknown = sorted(e for e, (_, c) in info.items() if not c)
        truth = max_packing(eligible)
        chosen = [eligible.get(s) for s in out["selected"]]
        ok = (
            None not in chosen
            and sum(map(len, chosen)) == len(set().union(*chosen) if chosen else set())
            and out["lower"] == len(chosen) <= truth <= out["upper"]
            and out["affected"] == affected
            and out["unknown"] == unknown
        )
        stats["optimal_claims"] += out["optimal"]
        if out["optimal"] and out["lower"] != truth:
            stats["proved_optimal_wrong"] += 1
        stats["violations"] += not ok
    return stats


# -- topology ---------------------------------------------------------------------------
def serial_sgs(order, assignment, tasks):
    end, busy = {}, {}
    for name in order:
        agent = assignment[name]
        duration = tasks[name]["options"][agent]["duration"]
        ready = max((end[p] for p in tasks[name]["parents"]), default=0)
        # Earliest feasible start on this agent's timeline (unit capacity, no preemption).
        start = ready
        for s, e in sorted(busy.get(agent, [])):
            if start + duration <= s:
                break
            start = max(start, e)
        busy.setdefault(agent, []).append((start, start + duration))
        end[name] = start + duration
    return max(end.values())


def reference(tasks, deadline, budget):
    names = sorted(tasks)
    best = None
    orders = [
        o
        for o in itertools.permutations(names)
        if all(o.index(p) < o.index(n) for n in names for p in tasks[n]["parents"])
    ]
    for agents in itertools.product(*(sorted(tasks[n]["options"]) for n in names)):
        assignment = dict(zip(names, agents, strict=True))
        cost = sum(tasks[n]["options"][assignment[n]]["cost"] for n in names)
        if cost > budget:
            continue
        span = min(serial_sgs(o, assignment, tasks) for o in orders)
        if span <= deadline and (best is None or (cost, span) < best):
            best = (cost, span)
    return best


def random_shop(rng):
    names = [f"t{i}" for i in range(rng.randint(1, 5))]
    agents = [f"a{i}" for i in range(rng.randint(1, 3))]
    tasks = {}
    for i, n in enumerate(names):
        parents = rng.sample(names[:i], rng.randint(0, min(2, i)))
        options = {
            a: {"duration": rng.randint(1, 5), "cost": rng.randint(0, 6)}
            for a in rng.sample(agents, rng.randint(1, len(agents)))
        }
        tasks[n] = {"parents": parents, "options": options}
    return tasks, rng.randint(3, 25), rng.randint(3, 30)


def valid(schedule, tasks, deadline):
    for n, row in schedule.items():
        d = tasks[n]["options"][row["agent"]]["duration"]
        if row["end"] - row["start"] != d or row["start"] < 0 or row["end"] > deadline:
            return False
        if any(schedule[p]["end"] > row["start"] for p in tasks[n]["parents"]):
            return False
    for a, b in itertools.combinations(schedule.values(), 2):
        if a["agent"] == b["agent"] and a["start"] < b["end"] and b["start"] < a["end"]:
            return False
    return True


def check_topology(cases, seed):
    rng = random.Random(seed)
    stats = {"cases": cases, "optimal": 0, "infeasible": 0, "other": 0, "mismatches": 0}
    for _ in range(cases):
        tasks, deadline, budget = random_shop(rng)
        out = topology.solve(tasks, deadline, budget, seconds=5)
        ref = reference(tasks, deadline, budget)
        if out["status"] == "optimal":
            stats["optimal"] += 1
            got = (out["total_cost"], out["makespan"])
            if ref != got or not valid(out["schedule"], tasks, deadline):
                stats["mismatches"] += 1
        elif out["status"] == "infeasible":
            stats["infeasible"] += 1
            stats["mismatches"] += ref is not None
        elif out["status"] == "feasible":
            # Time limit or fallback witness: must be valid and never better than the optimum.
            stats["other"] += 1
            got = (out["total_cost"], out["makespan"])
            if ref is None or got < ref or not valid(out["schedule"], tasks, deadline):
                stats["mismatches"] += 1
        else:
            stats["other"] += 1
    return stats


if __name__ == "__main__":
    report = {
        "independence": check_independence(3000, seed=44),
        "independence_beyond_exhaustive": check_independence(300, seed=45, large=True),
        "topology": check_topology(400, seed=39),
    }
    Path(__file__).with_name("engines_counter.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
