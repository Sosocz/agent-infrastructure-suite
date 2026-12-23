"""Cheapest configuration whose loss rate is certified, chosen on the same labelled units that certify it.

A configuration is any way to spend less: a shorter context, a smaller model, fewer retries, a lower precision, an
earlier exit, a compressed message between two models, an update that may forget. Its loss on a unit is 0 or 1 and is
decided by the caller: "the answer changed", "a task solved before is lost", "the final result is wrong".

Configurations are listed from the safest to the cheapest before the losses are seen. Each is tested in turn against
"loss rate > limit" with the exact binomial p-value, at the full level delta, and the walk stops at the first failure.
Guarantee: P(the configuration returned has a loss rate above `limit`) <= delta. A wrong answer requires rejecting the
first bad configuration of the list, which is one fixed test (Maurer 1995; Learn then Test, Angelopoulos et al. 2021).
No split of the data is needed, and the losses of the configurations may be dependent in any way.
"""

import json
import sys
from math import comb


def p_value(losses, units, limit):
    """P(Binomial(units, limit) <= losses)."""
    return sum(comb(units, k) * limit**k * (1 - limit) ** (units - k) for k in range(losses + 1))


def frontier(losses, limit, delta):
    if not (0 < limit < 1 and 0 < delta < 1 and losses and losses[0]):
        raise ValueError("invalid_request")
    units, chosen, tested = len(losses[0]), None, []
    if any(len(row) != units or any(x not in (0, 1) for x in row) for row in losses):
        raise ValueError("binary_losses_on_the_same_units_required")
    for i, row in enumerate(losses):
        p = p_value(sum(row), units, limit)
        tested.append({"configuration": i, "losses": sum(row), "p": p})
        if p > delta:
            break
        chosen = i
    return {"chosen": chosen, "tested": tested, "units": units}


def run(payload):
    return frontier(payload["losses"], payload["limit"], payload["delta"]) | {
        "assumptions": [
            "units_are_independent_draws_from_the_future_population",
            "order_of_configurations_fixed_before_the_losses",
            "losses_are_exact",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
