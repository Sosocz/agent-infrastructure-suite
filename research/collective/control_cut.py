"""Experimental synchronous gate placement on a versioned DAG, using OR-Tools."""

import json
from dataclasses import dataclass
from graphlib import TopologicalSorter
from hashlib import sha256
from time import perf_counter


@dataclass(frozen=True)
class Gate:
    cost: int
    risk_ppm: int
    delay_ms: int


def placement(
    graph, sources, effects, gates, *, risk_limit=None, latency_limit=None, cost_limit=None
):
    """Minimum declared cost. Latency is the longest added delay along a dependency path.
    Risk is a union bound, using one occurrence of each selected gate per trace.
    """
    from ortools.sat.python import cp_model

    from backend.engines.topology import minimum_gate_cut

    if (
        not sources
        or not effects
        or not (set(sources) | set(effects) | gates.keys()) <= graph.keys()
    ):
        raise ValueError("invalid endpoints")
    if len(graph) > 2048 or any(set(ps) - graph.keys() for ps in graph.values()):
        raise ValueError("invalid graph")
    for gate in gates.values():
        for number, maximum in [(gate.cost, 10**9), (gate.risk_ppm, 10**6), (gate.delay_ms, 10**9)]:
            if type(number) is not int or not 0 <= number <= maximum:
                raise ValueError("invalid gate")
    for bound in (risk_limit, latency_limit, cost_limit):
        if bound is not None and (type(bound) is not int or not 0 <= bound <= 10**13):
            raise ValueError("invalid constraint")
    nodes = list(TopologicalSorter(graph).static_order())
    data = [
        sorted((k, sorted(ps)) for k, ps in graph.items()),
        sorted(sources),
        sorted(effects),
        sorted((k, g.cost, g.risk_ppm, g.delay_ms) for k, g in gates.items()),
        risk_limit,
        latency_limit,
        cost_limit,
    ]
    revision = sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()
    result = {"revision": revision, "status": "infeasible", "gates": None}
    if risk_limit is None and latency_limit is None:
        selected = minimum_gate_cut(graph, sources, effects, {k: g.cost for k, g in gates.items()})
        if selected is None or (
            cost_limit is not None and sum(gates[k].cost for k in selected) > cost_limit
        ):
            return result
        status = "optimal"
    else:
        model = cp_model.CpModel()
        pick = {k: model.new_bool_var("gate_" + k) for k in gates}
        reachable = {k: model.new_bool_var("reach_" + k) for k in nodes}
        horizon = sum(g.delay_ms for g in gates.values())
        delay = {k: model.new_int_var(0, horizon, "end_" + k) for k in nodes}
        for k in nodes:
            guarded = pick.get(k, 0)
            if k in sources:
                model.add(reachable[k] + guarded >= 1)
            extra = gates[k].delay_ms * guarded if k in gates else 0
            model.add(delay[k] >= extra)
            for p in graph[k]:
                model.add(reachable[k] + guarded >= reachable[p])
                model.add(delay[k] >= delay[p] + extra)
            if k in effects:
                model.add(reachable[k] == 0)
                if latency_limit is not None:
                    model.add(delay[k] <= latency_limit)
        if risk_limit is not None and risk_limit < 10**6:
            model.add(sum(gates[k].risk_ppm * v for k, v in pick.items()) <= risk_limit)
        cost = sum(gates[k].cost * v for k, v in pick.items())
        if cost_limit is not None:
            model.add(cost <= cost_limit)
        model.minimize(cost)
        solver = cp_model.CpSolver()
        solver.parameters.num_workers = 1
        solver.parameters.max_time_in_seconds = 3
        state = solver.solve(model)
        status = solver.status_name(state).lower()
        if state not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return result | {"status": status}
        selected = {k for k, v in pick.items() if solver.value(v)}
    arrival = {}
    open_path = set()
    for k in nodes:
        arrival[k] = max((arrival[p] for p in graph[k]), default=0) + (
            gates[k].delay_ms if k in selected else 0
        )
        if k not in selected and (k in sources or any(p in open_path for p in graph[k])):
            open_path.add(k)
    if open_path.intersection(effects):
        raise AssertionError("invalid cut witness")
    return result | {
        "status": status,
        "gates": sorted(selected),
        "cost": sum(gates[k].cost for k in selected),
        "risk_ppm": min(10**6, sum(gates[k].risk_ppm for k in selected)),
        "latency_ms": max(arrival[k] for k in effects),
    }


if __name__ == "__main__":
    from random import Random

    for size in (32, 128, 512):
        rng = Random(2601)
        graph = {
            str(i): sorted({str(j) for j in (i - 1, i - 4, i - 7) if j >= 0}) for i in range(size)
        }
        gates = {
            k: Gate(rng.randint(1, 20), rng.randint(1, 8), rng.randint(1, 8))
            for k in graph
            if k not in ("0", str(size - 1))
        }
        for limits in ({}, {"risk_limit": 50, "latency_limit": 25}):
            start = perf_counter()
            out = placement(graph, {"0"}, {str(size - 1)}, gates, **limits)
            print(size, limits, out["status"], out.get("cost"), round(perf_counter() - start, 4))
