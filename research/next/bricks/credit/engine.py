"""Which memory causes success? Effect of each remembered item, from ordinary use with a little recorded chance.

At each task the memory proposes some items. Each one is shown with a known probability q, drawn independently. The
outcome y lies in [0, 1]. For an item proposed at this task, with a = 1 if it was shown,

    z = (y - b) (a / q - (1 - a) / (1 - q))

has for expectation, given the past, the effect of showing the item at this task, the other items being drawn as they
are. b is any guess made before the task: here the mean of the past outcomes. No model of the tasks is needed, and
the memory may choose what it proposes from the task and from the past: only the last draw must be honest.
With q = 1/2 for all, this effect is the Banzhaf index of the item.

Interval. x = (z / c + 1) / 2 lies in [0, 1] when c = 1 / floor. For any 0 < s < 1,
exp(s sum(x - mean) - (-log(1 - s) - s) sum (x - guess)^2) is a supermartingale even when the mean changes with time
(Fan et al. 2015, Howard et al. 2021). A few values of s are combined. The intervals of all items hold together, at all
times, with probability at least 1 - alpha: they can be read after each task.
"""

import json
import math
import sys

SPEEDS = (0.02, 0.05, 0.1, 0.2, 0.4, 0.7)


class Side:
    """Lower bound of the running mean of the conditional means of values in [0, 1]."""

    def __init__(self, risk):
        self.price, self.n, self.total, self.noise = math.log(len(SPEEDS) / risk), 0, 0.0, 0.0

    def see(self, x):
        guess = (0.5 + self.total) / (1 + self.n)
        self.noise += (x - guess) ** 2
        self.total += x
        self.n += 1

    def bound(self):
        if not self.n:
            return 0.0
        lost = min((self.price + (-math.log(1 - s) - s) * self.noise) / s for s in SPEEDS)
        return max(0.0, (self.total - lost) / self.n)


def credit(log, alpha, floor=0.2):
    """log: list of {"y": outcome, "shown": {item: true or false}, "q": {item: probability} or one number}."""
    if not log or not 0 < alpha < 1 or not 0 < floor <= 0.5:
        raise ValueError("invalid_request")
    names = sorted({i for row in log for i in row["shown"]})
    if not names:
        raise ValueError("no_item")
    c, risk = 1 / floor, alpha / (2 * len(names))
    low, high = ({i: Side(risk) for i in names} for _ in range(2))
    sums, before = dict.fromkeys(names, 0.0), 0.0
    for seen, row in enumerate(log):
        y, q = row["y"], row["q"]
        if not 0 <= y <= 1:
            raise ValueError("outcomes_between_0_and_1")
        b = (0.5 + before) / (1 + seen)
        for i, a in row["shown"].items():
            p = q[i] if isinstance(q, dict) else q
            if not floor <= p <= 1 - floor:
                raise ValueError("probability_outside_the_floor")
            z = (y - b) * (1 / p if a else -1 / (1 - p))
            sums[i] += z
            low[i].see((z / c + 1) / 2)
            high[i].see((1 - z / c) / 2)
        before += y
    out = {}
    for i in names:
        n = low[i].n
        least, most = c * (2 * low[i].bound() - 1), c * (1 - 2 * high[i].bound())
        out[i] = {
            "proposed": n,
            "effect": sums[i] / n,
            "at_least": max(-1.0, least),
            "at_most": min(1.0, most),
            "verdict": "helps" if least > 0 else "harms" if most < 0 else "open",
        }
    return {
        "items": out,
        "keep": [i for i in names if out[i]["verdict"] == "helps"],
        "remove": [i for i in names if out[i]["verdict"] == "harms"],
        "undecided": [i for i in names if out[i]["verdict"] == "open"],
    }


def run(payload):
    return credit(payload["log"], payload["alpha"], payload.get("floor", 0.2)) | {
        "assumptions": [
            "each_item_was_shown_by_an_honest_draw_with_the_recorded_probability",
            "number_of_items_known_in_advance",
            "effect_is_an_average_over_the_tasks_where_the_item_was_proposed",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
