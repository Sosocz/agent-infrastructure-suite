"""Joins evidence from several organisations about one claim, without their data and without counting a task twice.

A receipt says: "against the hypothesis that this claim is false, my tasks give an e-value of e". An e-value is a
number whose mean is at most 1 when the hypothesis is true: 20 or more happens at most one time in twenty.

Receipts on disjoint tasks are independent: their product is an e-value (Grunwald, de Heide and Koolen 2019), even when
each organisation decided to start after reading the previous receipts. Receipts that share tasks are not. For them, the
engine lists the largest groups of pairwise disjoint receipts, multiplies inside each group, and averages the groups
with weights fixed by the number of tasks, never by the e-values. An average of e-values is an e-value under any
dependence (Vovk and Wang 2021).

`betting` turns the outcomes of one organisation into its e-value, so that nothing else has to leave its walls.
"""

import json
import math
import sys

MOST = 5000  # groups listed inside one cluster of overlapping receipts


def betting(outcomes, bar):
    """e-value against "the mean is at most bar", outcomes in [0, 1] in the order they were seen."""
    if not 0 < bar < 1 or any(not 0 <= x <= 1 for x in outcomes):
        raise ValueError("invalid_request")
    logs = []
    for share in (0.05, 0.1, 0.2, 0.35, 0.5):  # fixed bets, averaged
        logs.append(sum(math.log1p(share / bar * (x - bar)) for x in outcomes))
    top = max(logs)
    return math.exp(min(700.0, top)) * sum(math.exp(v - top) for v in logs) / len(logs)


def clusters(tasks):
    """Receipts linked by common tasks, directly or not."""
    left, out = set(range(len(tasks))), []
    while left:
        todo, found = [left.pop()], []
        while todo:
            i = todo.pop()
            found.append(i)
            near = {j for j in left if tasks[i] & tasks[j]}
            left -= near
            todo.extend(near)
        out.append(sorted(found))
    return sorted(out)


def groups(members, tasks):
    """Largest sets of pairwise disjoint receipts (Bron and Kerbosch), None when there are too many."""
    free = {i: {j for j in members if j != i and not tasks[i] & tasks[j]} for i in members}
    out = []

    def grow(chosen, possible, seen):
        if len(out) > MOST:
            return
        if not possible and not seen:
            out.append(sorted(chosen))
            return
        pivot = max(possible | seen, key=lambda v: (len(free[v] & possible), -v))
        for v in sorted(possible - free[pivot]):
            grow([*chosen, v], possible & free[v], seen & free[v])
            possible = possible - {v}
            seen = seen | {v}

    grow([], set(members), set())
    return None if len(out) > MOST else out


def combine(receipts, alpha):
    if not receipts or not 0 < alpha < 1:
        raise ValueError("invalid_request")
    if len({json.dumps(r["claim"], sort_keys=True) for r in receipts}) > 1:
        raise ValueError("different_claims")
    if any(not r["tasks"] or len(set(r["tasks"])) < len(r["tasks"]) for r in receipts):
        raise ValueError("each_task_once_per_receipt")
    if any(not (math.isfinite(r["e"]) and r["e"] >= 0) for r in receipts):
        raise ValueError("invalid_e_value")
    tasks = [set(r["tasks"]) for r in receipts]
    total, parts = 0.0, []
    for members in clusters(tasks):
        listed = groups(members, tasks)
        if listed is None:  # still valid, weaker
            listed = [[i] for i in members]
        sizes = [sum(len(tasks[i]) for i in g) for g in listed]
        value = sum(
            n * math.prod(min(1e60, receipts[i]["e"]) for i in g) for n, g in zip(sizes, listed)
        ) / sum(sizes)
        total += math.log(value) if value > 0 else -math.inf
        parts.append({"receipts": len(members), "share_tasks": len(members) > 1, "e": value})
    e = math.exp(min(700.0, total))
    ignored = math.prod(min(1e60, r["e"]) for r in receipts)
    return {
        "e": e,
        "needed": 1 / alpha,
        "proven": e >= 1 / alpha,
        "parts": parts,
        "distinct_tasks": len(set().union(*tasks)),
        "tasks_counted_twice": sum(map(len, tasks)) - len(set().union(*tasks)),
        "product_if_overlap_were_ignored": ignored,
        "organisations": len({r["by"] for r in receipts}),
    }


def run(payload):
    return combine(payload["receipts"], payload["alpha"]) | {
        "assumptions": [
            "each_receipt_is_an_honest_e_value_signed_elsewhere",
            "different_tasks_have_independent_outcomes",
            "a_task_has_the_same_fingerprint_everywhere",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
