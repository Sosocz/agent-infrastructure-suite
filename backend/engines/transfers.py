"""Resume the unfinished subgraph. Tasks are opaque IDs, not instructions."""

from heapq import heapify, heappop, heappush


def plan(dependencies: dict[str, list[str]], completed: list[str]) -> dict:
    if not dependencies or not all(isinstance(t, str) and t for t in dependencies):
        raise ValueError("invalid_tasks")
    done = set(completed)
    if len(done) != len(completed) or not done.issubset(dependencies):
        raise ValueError("invalid_completed")
    children = {t: [] for t in dependencies if t not in done}
    degree = dict.fromkeys(children, 0)
    required = set()
    for task, parents in dependencies.items():
        if isinstance(parents, str) or len(set(parents)) != len(parents):
            raise ValueError("invalid_dependencies")
        for parent in parents:
            if parent not in dependencies:
                raise ValueError("missing_dependency")
            if task in done:
                if parent not in done:
                    raise ValueError("inconsistent_history")
            elif parent in done:
                required.add(parent)
            else:
                degree[task] += 1
                children[parent].append(task)
    # Completed tasks also need to admit an actual execution order.
    if done:
        order({t: dependencies[t] for t in done})
    queue = [t for t, n in degree.items() if not n]
    ready = sorted(queue)
    heapify(queue)
    remaining = []
    while queue:
        task = heappop(queue)
        remaining.append(task)
        for child in children[task]:
            degree[child] -= 1
            if not degree[child]:
                heappush(queue, child)
    if len(remaining) != len(children):
        raise ValueError("cycle")
    return {"remaining": remaining, "ready": ready, "required_results": sorted(required)}


def order(graph):
    from graphlib import CycleError, TopologicalSorter

    try:
        return list(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        raise ValueError("cycle") from exc


def descendants(dependencies, changed):
    """Smallest successor-closed superset of the changed vertices. Reject cycles."""
    from collections import deque

    affected = set(changed)
    if not affected <= dependencies.keys():
        raise ValueError("unknown_changed_node")
    children = {v: [] for v in dependencies}
    for v, parents in dependencies.items():
        for parent in parents:
            if parent not in children:
                raise ValueError("missing_dependency")
            children[parent].append(v)
    order(dependencies)
    queue = deque(affected)
    while queue:
        for child in children[queue.popleft()]:
            if child not in affected:
                queue.append(child)
                affected.add(child)
    return affected


def revalidate(graph, completed, previous, current, authorized, external=()):
    plan(graph, completed)
    if not (set(previous) | set(current) | set(authorized) | set(external)) <= graph.keys():
        raise ValueError("unknown_node")
    done = set(completed)
    eligible = (done & set(authorized)) - set(external)
    stable = {
        key
        for key in eligible
        if key in previous and previous[key] and previous[key] == current.get(key)
    }
    invalid = descendants(graph, done - stable)
    reusable = done - invalid
    resume = plan(graph, list(reusable))
    resume["ready"] = sorted(set(resume["ready"]) - set(external))
    return {
        "revalidate": sorted(invalid),
        "reusable": sorted(reusable),
        "manual": sorted(set(external) - reusable),
        "plan": resume,
    }
