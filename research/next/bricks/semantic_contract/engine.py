"""Fewest fields that preserve every decision of a declared family, with an exact bound on new rows.

Two rows with different decisions must differ on a transmitted field. Each such pair gives a set of fields, one of
which must be kept: a weighted hitting set (decision reducts, Skowron and Rauszer 1992). Solved exactly by branch and
bound; past the node budget the best cover found is returned with a lower bound and `optimal: false`.

The receiver looks the transmitted fields up in the table of seen cells. A cell never seen, or seen with two decisions,
asks for the source again. On separate calibration rows, the silent error rate and the reopening rate get one-sided
exact binomial bounds, each at level alpha / 2.
"""

import json
import sys
from math import comb


def upper(k, n, alpha):
    """Exact (Clopper-Pearson) upper bound on a rate after k events in n draws."""
    if k == n:
        return 1.0
    low, high = k / n, 1.0
    for _ in range(50):
        mid = (low + high) / 2
        tail = sum(comb(n, i) * mid**i * (1 - mid) ** (n - i) for i in range(k + 1))
        low, high = (mid, high) if tail > alpha else (low, mid)
    return high


def conflicts(rows, decisions):
    """Minimal sets of differing fields (bit masks), and the number of pairs no field can separate."""
    first = {}
    for row, d in zip(rows, decisions):
        first.setdefault(tuple(row), set()).add(d)
    seen = [(r, d) for r, ds in first.items() for d in ds]
    masks, hopeless = set(), 0
    for i, (a, da) in enumerate(seen):
        for b, db in seen[:i]:
            if da != db:
                mask = sum(1 << f for f, (x, y) in enumerate(zip(a, b)) if x != y)
                hopeless += not mask
                if mask:
                    masks.add(mask)
    kept = []
    for m in sorted(masks, key=int.bit_count):
        if not any(k & m == k for k in kept):
            kept.append(m)
    return kept, hopeless


def bits(mask):
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


def greedy(masks, costs):
    chosen, left = 0, masks
    while left:
        gain = {}
        for m in left:
            for f in bits(m):
                gain[f] = gain.get(f, 0) + 1
        best = max(gain, key=lambda f: (gain[f] / costs[f], -f))
        chosen |= 1 << best
        left = [m for m in left if not m >> best & 1]
    return chosen


def floor(masks, costs):
    """Disjoint sets each need their own field: a valid lower bound."""
    used, total = 0, 0.0
    for m in masks:
        if not m & used:
            used |= m
            total += min(costs[f] for f in bits(m))
    return total


def cover(masks, costs, budget):
    price = lambda s: sum(costs[f] for f in bits(s))
    best = greedy(masks, costs)
    for f in sorted(bits(best), key=lambda f: -costs[f]):  # drop what became useless
        if all(m & (best & ~(1 << f)) for m in masks):
            best &= ~(1 << f)
    best_cost, nodes = price(best), 0

    def search(chosen, banned, spent, left):
        nonlocal best, best_cost, nodes
        nodes += 1
        if nodes > budget:
            return
        if not left:
            if spent < best_cost - 1e-12:
                best, best_cost = chosen, spent
            return
        open_ = [m & ~banned for m in left]
        if not all(open_) or spent + floor(open_, costs) >= best_cost - 1e-12:
            return
        for f in list(bits(min(open_, key=int.bit_count))):
            if not banned >> f & 1:
                search(
                    chosen | 1 << f, banned, spent + costs[f], [m for m in left if not m >> f & 1]
                )
                banned |= 1 << f

    search(0, 0, 0.0, masks)
    done = nodes <= budget
    return best, best_cost, done, best_cost if done else floor(masks, costs)


def table(rows, decisions, fields):
    cells = {}
    for row, d in zip(rows, decisions):
        cells.setdefault(tuple(row[f] for f in fields), set()).add(d)
    return {k: next(iter(v)) if len(v) == 1 else None for k, v in cells.items()}


def audit(cells, fields, rows, decisions, alpha):
    silent = reopened = 0
    for row, d in zip(rows, decisions):
        said = cells.get(tuple(row[f] for f in fields))
        reopened += said is None
        silent += said is not None and said != d
    n = len(rows)
    return {
        "rows": n,
        "silent_errors": silent,
        "silent_error_at_most": upper(silent, n, alpha / 2),
        "reopened": reopened,
        "reopened_at_most": upper(reopened, n, alpha / 2),
    }


def contract(fields, rows, decisions, costs=None, calibration=None, alpha=0.05, budget=20_000):
    """`decisions` maps each task of the family to one decision per row."""
    if not rows or any(len(r) != len(fields) for r in rows) or not decisions or not 0 < alpha < 1:
        raise ValueError("invalid_request")
    if any(len(d) != len(rows) for d in decisions.values()):
        raise ValueError("one_decision_per_row_and_task")
    costs = [float(costs.get(f, 1)) if costs else 1.0 for f in fields]
    if min(costs) <= 0:
        raise ValueError("positive_costs_required")
    names = sorted(decisions)
    joint = [json.dumps([decisions[t][i] for t in names]) for i in range(len(rows))]
    masks, hopeless = conflicts(rows, joint)
    chosen, cost, optimal, at_least = cover(masks, costs, budget)
    kept = list(bits(chosen))
    out = {
        "fields": [fields[f] for f in kept],
        "cost": cost,
        "full_cost": sum(costs),
        "optimal": optimal,
        "cost_at_least": at_least,
        "inseparable_pairs": hopeless,
        "cells": len(table(rows, joint, kept)),
        "calibration": None,
    }
    if calibration and calibration["rows"]:
        truth = [
            json.dumps([calibration["decisions"][t][i] for t in names])
            for i in range(len(calibration["rows"]))
        ]
        out["calibration"] = audit(
            table(rows, joint, kept), kept, calibration["rows"], truth, alpha
        )
    return out


def run(p):
    return contract(
        p["fields"],
        p["rows"],
        p["decisions"],
        p.get("costs"),
        p.get("calibration"),
        p.get("alpha", 0.05),
    ) | {
        "assumptions": [
            "the_listed_decisions_are_the_only_uses_of_the_message",
            "calibration_rows_are_independent_draws_of_the_future_rows",
            "calibration_rows_did_not_choose_the_fields",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
