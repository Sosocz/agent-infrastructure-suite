"""One effective row per charge, billed preferred to estimated."""

from collections import Counter
from fractions import Fraction


def unit_cost(total_micros: int, validated: int) -> dict[str, str] | None:
    """Return a reduced rational safe even in JSON consumers limited to binary64."""
    if any(type(n) is not int or n < 0 for n in (total_micros, validated)):
        raise ValueError("invalid_totals")
    if not validated:
        return None
    ratio = Fraction(total_micros, validated)
    return {"num": str(ratio.numerator), "den": str(ratio.denominator)}


def ledger(rows):
    entries = {}
    for row in rows:
        if (
            type(row["amount_micros"]) is not int
            or not 0 <= row["amount_micros"] <= 10**12
            or row.get("currency", "EUR") != "EUR"
            or row["basis"] not in ("estimated", "billed")
            or row["outcome"] not in ("failed", "success")
        ):
            raise ValueError("invalid_charge")
        group = entries.setdefault(row["charge_id"], {})
        if group:
            previous = next(iter(group.values()))
            if any(previous[k] != row[k] for k in ("category", "model", "attempt", "outcome")):
                raise ValueError("charge_conflict")
        if group.setdefault(row["basis"], row) != row:
            raise ValueError("charge_conflict")
    return [g.get("billed") or g["estimated"] for g in entries.values()]


def costs(rows, *, legacy=False, expected=(), finalized=()):
    amounts, categories, models = Counter(), Counter(), Counter()
    attempts = set()
    current = ledger(rows)
    for row in current:
        amount = row["amount_micros"]
        amounts[row["basis"]] += amount
        categories[row["category"]] += amount
        models[row["model"]] += amount
        attempts.add(row["attempt"])
        if row["outcome"] == "failed":
            amounts["failed"] += amount
    result = {
        "billed_micros": amounts["billed"],
        "estimated_micros": amounts["estimated"],
        "failed_micros": amounts["failed"],
        "total_micros": sum(categories.values()),
        "by_category": dict(categories),
        "by_model": dict(models),
        "attempts": len(attempts),
        "charges": len(current),
        "settled": bool(current) and all(x["basis"] == "billed" for x in current),
    }
    if not legacy:
        complete = (
            bool(expected)
            and set(finalized) == set(expected)
            and (not current or result["settled"])
        )
        result.update(
            known_charges_settled=result["settled"],
            ledger_complete=complete,
            cost_lower_micros=amounts["billed"],
            cost_upper_micros=amounts["billed"] if complete else None,
        )
    return result


def minimum_inspection(weights, prices, deficit, *, mandatory=(), max_steps=2_000_000):
    """0/1 covering knapsack. One decreasing pass per item, immutable backpointers."""
    from math import gcd

    required = set(mandatory)
    if (
        type(deficit) is not int
        or deficit < 0
        or weights.keys() != prices.keys()
        or not required <= weights.keys()
        or any(type(w) is not int or w <= 0 for w in weights.values())
        or any(type(c) is not int or c < 0 for c in prices.values())
    ):
        raise ValueError("invalid_inspection")
    selected = sorted(required)
    target = max(0, deficit - sum(weights[i] for i in required))
    options = sorted(weights.keys() - required)
    if target > sum(weights[i] for i in options):
        return None
    if target:
        scale = gcd(*(weights[i] for i in options))
        need = (target + scale - 1) // scale
        if need * len(options) > max_steps:
            raise ValueError("inspection_limit")
        # No tuple copies and no item reuse: every predecessor is read before it is updated.
        best = [None] * (need + 1)
        best[0] = (0, None)
        for key in options:
            gain = weights[key] // scale
            for prev in range(need - 1, -1, -1):
                state = best[prev]
                if state is None:
                    continue
                new = min(need, prev + gain)
                price = state[0] + prices[key]
                if best[new] is None or price < best[new][0]:
                    best[new] = (price, (key, state[1]))
        cursor = best[need][1]
        while cursor:
            key, cursor = cursor
            selected.append(key)
    return {
        "items": sorted(selected),
        "cost_micros": sum(prices[i] for i in selected),
        "gain": sum(weights[i] for i in selected),
    }


def budget_state(bill, cap):
    if bill["cost_lower_micros"] > cap:
        return "fail"
    upper = bill["cost_upper_micros"]
    return "pass" if upper is not None and upper <= cap else "unknown"
