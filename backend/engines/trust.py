"""Federate mandatory checks without a compensating score."""

from collections.abc import Mapping


def assess_profile(policy, results):
    """Policy is selected independently from the submitted observations."""
    if (
        not policy
        or set(results) - set(policy)
        or any(level not in ("critical", "major", "info") for level in policy.values())
    ):
        raise ValueError("invalid_policy")
    required = {key: results.get(key) for key, level in policy.items() if level != "info"}
    if not required:
        raise ValueError("no_required_checks")
    return assess(required)


def assess(checks: Mapping[str, bool | None]) -> dict:
    if not checks or any(
        not isinstance(k, str) or not k.strip() or (v is not None and type(v) is not bool)
        for k, v in checks.items()
    ):
        raise ValueError("invalid_checks")
    failures = sorted(k for k, v in checks.items() if v is False)
    unknown = sorted(k for k, v in checks.items() if v is None)
    return {
        "decision": "reject" if failures else "unknown" if unknown else "accept",
        "violations": failures,
        "unknown": unknown,
    }


def _combine(states):
    """Conjunction on mandatory checks, with explicit lack of evidence."""
    result = True
    for value in states:
        if value is False:
            return False
        if value is None:
            result = None
    return result


class CheckGraph:
    """Experimental in-memory projection. One writer, fixed DAG of pure conjunctions.

    A node depends only on its own check and on its parents' *decisions*.
    Evidence, versions and audit metadata are never taken from this cache.
    """

    def __init__(self, dependencies, checks):
        from backend.engines.transfers import order

        if not dependencies or set(checks) - dependencies.keys():
            raise ValueError("invalid_checks")
        self._parents = {task: tuple(parents) for task, parents in dependencies.items()}
        self._children = {task: [] for task in dependencies}
        for task, parents in self._parents.items():
            if len(set(parents)) != len(parents) or not set(parents) <= dependencies.keys():
                raise ValueError("invalid_dependency")
            for parent in parents:
                self._children[parent].append(task)
        self._order = order(self._parents)
        self._index = {task: i for i, task in enumerate(self._order)}
        self._local = dict.fromkeys(dependencies)
        self._validate(checks)
        self._local.update(checks)
        self._values = self.full()

    def _validate(self, changes):
        if any(
            task not in self._local or (v is not None and type(v) is not bool)
            for task, v in changes.items()
        ):
            raise ValueError("invalid_checks")

    def _compute(self, task, values):
        return _combine([self._local[task], *(values[p] for p in self._parents[task])])

    def full(self):
        values = {}
        for task in self._order:
            values[task] = self._compute(task, values)
        return values

    def snapshot(self):
        return self._values.copy()

    def update(self, changes):
        from heapq import heapify, heappop, heappush

        self._validate(changes)
        scheduled = {k for k, v in changes.items() if self._local[k] is not v}
        queue = [self._index[k] for k in scheduled]
        heapify(queue)
        self._local.update(changes)
        while queue:
            task = self._order[heappop(queue)]
            current = self._compute(task, self._values)
            if current is self._values[task]:
                continue
            self._values[task] = current
            for child in self._children[task]:
                if child not in scheduled:
                    scheduled.add(child)
                    heappush(queue, self._index[child])
        return len(scheduled)

    def update_hybrid(self, changes, budget):
        """R12 (experimental): local propagation bounded by ``budget`` node evaluations.

        When the budget is exhausted, the partially propagated values are DISCARDED and every node
        is recomputed from the final inputs (a single consistent snapshot). No intermediate
        projection is returned. Total work <= budget + n evaluations. With
        ``budget = hybrid_budget(n, full_cost_per_node / local_cost_per_node)`` this is the classic
        ski-rental rule: total time <= 2 x min(local time, full time) (deterministic, 2-competitive).
        """
        from heapq import heapify, heappop, heappush

        if type(budget) is not int or budget < 0:
            raise ValueError("invalid_budget")
        self._validate(changes)
        scheduled = {k for k, v in changes.items() if self._local[k] is not v}
        queue = [self._index[k] for k in scheduled]
        heapify(queue)
        self._local.update(changes)
        evaluations = 0
        while queue:
            if evaluations >= budget:
                self._values = self.full()
                return {"mode": "full", "evaluations": evaluations + len(self._order)}
            task = self._order[heappop(queue)]
            evaluations += 1
            current = self._compute(task, self._values)
            if current is self._values[task]:
                continue
            self._values[task] = current
            for child in self._children[task]:
                if child not in scheduled:
                    scheduled.add(child)
                    heappush(queue, self._index[child])
        return {"mode": "local", "evaluations": evaluations}


def hybrid_budget(nodes: int, full_over_local: float) -> int:
    """Local evaluations allowed before falling back: n x (full cost per node / local cost per node).

    The ratio is a measured machine constant, not a guarantee. A wrong ratio keeps the result exact
    and only weakens the 2-competitive time bound.
    """
    if type(nodes) is not int or nodes < 0 or not full_over_local > 0:
        raise ValueError("invalid_budget")
    return int(nodes * full_over_local)
