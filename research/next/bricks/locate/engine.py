"""Which of these memories is wrong, when only the outcome of whole tasks is seen.

A task uses a group of memories and ends well or badly. A bad ending says that one of the group may be stale, not which.
This is noisy group testing (Dorfman 1943; Cuturi, Teboul and Vert 2020 for the Bayesian choice of groups).

Declared rates: `detect` = P(task fails | the group holds a stale memory), `noise` = P(task fails | it holds none).
Both may depend on the size of the group: long tasks fail more often, and the best size is then often a small one.
At most `most` memories are stale. Every possible set S of stale memories has a likelihood L(S). With weights w fixed
beforehand, sum of w(T) L(T) / L(S) is a martingale of mean 1 when S is the truth, for groups chosen in any way from the
past. By Ville's inequality the sets with  L(S) >= alpha * sum of w(T) L(T)  hold the truth at every time, together, with
probability at least 1 - alpha. A memory in all of these sets is stale, a memory in none of them is fresh.

`most` may be wrong: then a stale memory can be called fresh. So the search ends with a check that does not use it: ask
tasks that use every memory called fresh. If one of them is stale, the product of (1 - detect) / (1 - noise) over
successes and detect / noise over failures, inverted, is a martingale of mean 1: it confirms wrongly with probability at
most alpha.

The next group is the one that teaches the most (mutual information), built one memory at a time. If no group is allowed
to be chosen, give the groups that ordinary tasks used: the guarantee is the same, only slower.
"""

import json
import math
import sys
from itertools import combinations

LIMIT = 12000  # sets of stale memories


def sets(n, most):
    if sum(math.comb(n, k) for k in range(most + 1)) > LIMIT:
        raise ValueError("too many possible sets: fewer items or a smaller `most`")
    return [sum(1 << i for i in c) for k in range(most + 1) for c in combinations(range(n), k)]


def prior(family, n, most):
    """Each number of stale memories is equally likely, then each set of that size."""
    return [1 / (most + 1) / math.comb(n, s.bit_count()) for s in family]


def entropy(p):
    return 0.0 if p <= 0 or p >= 1 else -p * math.log2(p) - (1 - p) * math.log2(1 - p)


class Locate:
    def __init__(self, n, most, detect, noise, alpha=0.05):
        """detect, noise: one rate, or one per size of group (1, 2, 3...), the last one serving for larger groups."""
        self.rates = list(
            zip(*(r if isinstance(r, (list, tuple)) else [r] for r in (detect, noise)), strict=True)
        )
        if not (
            self.rates
            and all(0 < b < d < 1 for d, b in self.rates)
            and 0 < alpha < 1
            and 1 <= most <= n
        ):
            raise ValueError("need 0 < noise < detect < 1 and 1 <= most <= items")
        self.n, self.alpha = n, alpha
        self.family = sets(n, most)
        self.start = prior(self.family, n, most)
        self.belief = self.start[:]  # start * likelihood, rescaled

    def rate(self, size):
        return self.rates[min(size, len(self.rates)) - 1]

    def see(self, group, failed):
        g = sum(1 << i for i in group)
        detect, noise = self.rate(len(group))
        hit, miss = (detect, noise) if failed else (1 - detect, 1 - noise)
        self.belief = [b * (hit if s & g else miss) for b, s in zip(self.belief, self.family)]
        total = sum(self.belief)
        self.belief = [b / total for b in self.belief]

    def plausible(self):
        """L(S) / sum w L >= alpha, that is belief(S) / start(S) >= alpha."""
        return [s for s, b, w in zip(self.family, self.belief, self.start) if b >= self.alpha * w]

    def verdict(self):
        left = self.plausible()
        union, common = 0, (1 << self.n) - 1
        for s in left:
            union |= s
            common &= s
        pick = lambda mask: [i for i in range(self.n) if mask >> i & 1]
        return {
            "stale": pick(common) if left else [],
            "fresh": pick(~union),
            "sets_left": len(left),
        }

    def next_group(self, largest):
        """Greedy: add one memory at a time, keep the size that teaches the most."""
        group, best, kept = 0, 0.0, 0
        live = [(s, b) for s, b in zip(self.family, self.belief) if b > 1e-9]
        while group.bit_count() < largest:
            detect, noise = self.rate(group.bit_count() + 1)
            spread = entropy(detect) - entropy(noise)
            base = sum(b for s, b in live if s & group)
            out = [(s, b) for s, b in live if not s & group]
            gain = [0.0] * self.n
            for s, b in out:
                while s:
                    low = s & -s
                    gain[low.bit_length() - 1] += b
                    s ^= low
            options = []
            for i in range(self.n):
                if not group >> i & 1:
                    hit = base + gain[i]
                    fail = hit * detect + (1 - hit) * noise
                    options.append((entropy(fail) - entropy(noise) - hit * spread, -i))
            info, i = max(options)
            if info <= best + 1e-12 and len(self.rates) == 1:
                break  # same rates for every size: going on teaches less and less
            group |= 1 << -i
            if info > best + 1e-12:
                kept, best = group, info
        return [i for i in range(self.n) if kept >> i & 1], best


def confirm(checks, detect, noise, alpha):
    """checks: did each task using all the memories called fresh fail? "yes", "no" or "ask again"."""
    ratio = 1.0  # likelihood if none is stale / likelihood if one is
    for failed in checks:
        ratio *= noise / detect if failed else (1 - noise) / (1 - detect)
        if ratio >= 1 / alpha:
            return "yes"
        if ratio <= alpha:
            return "no"
    return "ask again"


def run(payload):
    items = payload["items"]
    if len(set(items)) != len(items):
        raise ValueError("items must be distinct")
    where = {x: i for i, x in enumerate(items)}
    state = Locate(
        len(items),
        int(payload["most"]),
        payload["detect"],
        payload["noise"],
        payload.get("alpha", 0.05),
    )
    for row in payload["history"]:
        state.see([where[x] for x in row["group"]], bool(row["failed"]))
    found = state.verdict()
    group, info = state.next_group(int(payload.get("largest_group", len(items))))
    done = len(found["stale"]) + len(found["fresh"]) == len(items)
    sure = (
        confirm(payload.get("checks", []), *state.rate(len(found["fresh"])), state.alpha)
        if done
        else "search first"
    )
    return {
        "fresh_confirmed": sure,
        "stale": [items[i] for i in found["stale"]],
        "fresh": [items[i] for i in found["fresh"]],
        "undecided": [x for i, x in enumerate(items) if i not in found["stale"] and i not in found["fresh"]],
        "sets_left": found["sets_left"],
        "done": done,
        "next_group": ([items[i] for i in found["fresh"]] if sure == "ask again" else []) if done else [items[i] for i in group],
        "information_of_the_next_task_in_bits": 0.0 if done else round(info, 4),
        "chance_of_being_stale": {x: round(sum(b for s, b in zip(state.family, state.belief) if s >> i & 1), 4) for i, x in enumerate(items)},
        "assumptions": [
            "at most the declared number of memories are stale, unless the final check is made",
            "the two failure rates are right, whatever the group",
            "nothing goes stale during the search",
        ],
    }  # fmt: skip


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
