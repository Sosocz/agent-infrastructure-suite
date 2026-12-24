"""Which memory to check next, with few checks. No law of contamination is assumed: only what was observed is used.

Each memory has a kind: checked, or copied from an own answer with a weak, medium or strong vote. For each kind the
engine counts how often a check found it wrong. Old counts fade, so that the estimate follows a world that changes.
The memory to check is the one with the largest  (chance of being wrong) x (recent use).  The chance is drawn from its
Beta posterior, not averaged: little known kinds get tried (discounted Thompson sampling, Raj and Kalyani 2017).

When a memory proves wrong, everything that was answered with its help is doubtful too: these descendants are named, to
be answered again (truth maintenance, Doyle 1979).
"""

import json
import random
import sys

FADE, USE_FADE = 0.97, 0.98  # per check, per task
KINDS = ("checked", "weak", "medium", "strong")


def kind(margin):
    """Share of the votes for the answer given."""
    return "weak" if margin < 0.6 else "medium" if margin < 0.9 else "strong"


class Upkeep:
    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        self.kind, self.parents, self.children, self.use = {}, {}, {}, {}
        self.wrong, self.right = dict.fromkeys(KINDS, 0.5), dict.fromkeys(KINDS, 0.5)
        self.scale = 1.0  # uses are stored divided by the fading so far

    def add(self, item, kind, parents=()):
        self.forget(item)
        self.kind[item], self.parents[item], self.use[item] = kind, tuple(parents), self.scale
        for p in parents:
            self.children.setdefault(p, set()).add(item)

    def forget(self, item):
        if item in self.kind:
            for p in self.parents.pop(item):
                self.children.get(p, set()).discard(item)
            del self.kind[item], self.use[item]
            self.children.pop(item, None)

    def used(self, items):
        """Memories that helped the last task."""
        self.scale /= USE_FADE
        for i in items:
            self.use[i] += self.scale

    def pick(self, but=()):
        """The memory to check now, or None."""
        chance = {k: self.rng.betavariate(self.wrong[k], self.right[k]) for k in KINDS}
        left = [i for i in self.kind if i not in but]
        return max(left, key=lambda i: chance[self.kind[i]] * self.use[i], default=None)

    def result(self, item, wrong):
        """What a check said. Returns the descendants to answer again, closest first."""
        for table in (self.wrong, self.right):
            for k in KINDS:
                table[k] = 0.5 + FADE * (table[k] - 0.5)
        (self.wrong if wrong else self.right)[self.kind[item]] += 1
        return self.descendants(item) if wrong else []

    def descendants(self, item):
        out, seen, todo = [], {item}, [item]
        for i in todo:
            for c in sorted(self.children.get(i, ()), key=str):
                if c not in seen and self.kind.get(c, "checked") != "checked":
                    seen.add(c)
                    out.append(c)
                    todo.append(c)
        return out


def run(payload):
    u = Upkeep(payload.get("seed", 0))
    names = [m["name"] for m in payload["memories"]]
    if len(set(names)) != len(names):
        raise ValueError("memories must have distinct names")
    for m in payload["memories"]:
        u.add(
            m["name"],
            "checked" if m["checked"] else kind(m["agreement"]),
            [p for p in m.get("from", []) if p in names],
        )
        u.use[m["name"]] = float(m["uses"])
    redo = []
    for c in payload["checks"]:
        if c.get("name") in u.kind:
            redo += [d for d in u.result(c["name"], c["wrong"]) if d not in redo]
            u.kind[c["name"]] = "checked"
        else:  # a memory that is gone: only its kind still teaches something
            u.kind["?"] = c["kind"]
            u.result("?", c["wrong"])
            del u.kind["?"]
    chosen, seen = [], {c.get("name") for c in payload["checks"]}
    while len(chosen) < int(payload["budget"]) and (best := u.pick(seen)) is not None:
        chosen.append(best)
        seen.add(best)
    return {
        "check_next": chosen,
        "answer_again": redo,
        "chance_of_being_wrong": {
            k: round(u.wrong[k] / (u.wrong[k] + u.right[k]), 3) for k in KINDS
        },
        "assumptions": [
            "a check tells the truth",
            "which memories helped an answer is recorded",
            "memories of one kind are wrong about as often as each other",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
