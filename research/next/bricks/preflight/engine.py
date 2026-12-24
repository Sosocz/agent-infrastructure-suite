"""Is this experiment worth its cost? Decided on a small sample, before the long collection.

Each check is one way an experiment has already been lost here: answers cut by the limit, answers nobody can read, a
model that lacks the skill the experiment takes for granted, arms that do not differ only by what is studied, a budget
that does not hold, too few tasks to see the effect announced.

A skill is never assumed: it is `shown` when the exact lower bound (Clopper and Pearson 1934) of its success rate reaches
the level needed, `absent` when the upper bound stays under it, and otherwise more questions are asked. A rate of invalid
answers stops the experiment when it is significantly above the rate allowed (exact binomial test).
"""

import json
import math
import sys

RISK = 0.05


def tail(k, n, p):
    """P(Binomial(n, p) >= k)."""
    return sum(math.comb(n, j) * p**j * (1 - p) ** (n - j) for j in range(k, n + 1))


def bounds(k, n, risk=RISK):
    """Exact one-sided bounds, each wrong with probability at most `risk`."""

    def solve(ok):
        low, high = 0.0, 1.0
        for _ in range(50):
            mid = (low + high) / 2
            low, high = (mid, high) if ok(mid) else (low, mid)
        return low

    return (
        0.0 if k == 0 else solve(lambda p: tail(k, n, p) <= risk),
        1.0 if k == n else solve(lambda p: 1 - tail(k + 1, n, p) > risk),
    )


def questions_needed(needed):
    """Fewest questions that can show a skill, all answered well."""
    return math.ceil(math.log(RISK) / math.log(needed))


def allowed(planned, max_invalid):
    """Invalid answers an arm may hold in the end. One more, and it is void for certain: stop there."""
    return math.floor(max_invalid * planned)


def run(payload):
    arms, limit = payload["arms"], payload.get("max_invalid", 0.02)
    if not arms or any(not rows for rows in arms.values()):
        raise ValueError("a sample is needed for every arm")
    checks = []

    def add(check, state, seen, wanted):
        checks.append({"check": check, "state": state, "seen": seen, "wanted": wanted})

    for kind, name in (
        ("cut", "answers cut by the limit"),
        ("unreadable", "answers in an unknown format"),
    ):
        for arm, rows in arms.items():
            k, n = sum(bool(r[kind]) for r in rows), len(rows)
            state = "stop" if k and tail(k, n, limit) <= RISK else "warn" if k else "ok"
            if state != "ok" or arm == next(iter(arms)):
                add(f"{name}, {arm}", state, f"{k} of {n}", f"at most {limit:.0%}")
    for name, s in payload.get("skills", {}).items():
        low, high = bounds(s["right"], s["asked"])
        state = "ok" if low >= s["needed"] else "stop" if high < s["needed"] else "more"
        wanted = f"at least {s['needed']:.0%} shown" + (
            f", {questions_needed(s['needed'])} questions or more" if state == "more" else ""
        )
        add(
            f"skill, {name}",
            state,
            f"{s['right']} of {s['asked']}, between {low:.0%} and {high:.0%}",
            wanted,
        )
    if r := payload.get("repeat"):
        gone = r["asked"] - r["same"]
        add(
            "same question asked twice",
            "ok" if gone == 0 else "warn",
            f"{gone} of {r['asked']} answers changed",
            "none, or measure this noise with a repeated arm",
        )
    settings, varied = payload.get("settings", {}), set(payload.get("varied", []))
    keys = {k for s in settings.values() for k in s} - varied
    uneven = sorted(
        k
        for k in keys
        if len({json.dumps(s.get(k), sort_keys=True) for s in settings.values()}) > 1
    )
    if settings:
        add(
            "same conditions in every arm",
            "stop" if uneven else "ok",
            f"differ: {', '.join(uneven)}" if uneven else "same",
            f"only {', '.join(sorted(varied)) or 'nothing'} may differ",
        )
    lists = {json.dumps([r.get("task") for r in rows]) for rows in arms.values()}
    add(
        "same tasks in every arm",
        "ok" if len(lists) == 1 else "stop",
        "same" if len(lists) == 1 else "different",
        "same tasks, same order",
    )
    cost = {a: sum(r["tokens"] for r in rows) / len(rows) for a, rows in arms.items()}
    if payload.get("equal_tokens") and max(cost.values()) > 1.1 * min(cost.values()):
        add(
            "equal token budgets",
            "stop",
            f"{min(cost.values()):.0f} to {max(cost.values()):.0f} tokens per task",
            "10% apart at most",
        )
    planned = payload["planned"]
    total = round(sum(cost.values()) * planned)
    if budget := payload.get("budget_tokens"):
        add(
            "cost of the whole collection",
            "ok" if total <= budget else "stop",
            f"{total} tokens",
            f"at most {budget}",
        )
    if effect := payload.get("effect"):
        p = min(
            max(
                sum(r["right"] for rows in arms.values() for r in rows)
                / sum(map(len, arms.values())),
                0.05,
            ),
            0.95,
        )
        tasks = math.ceil(
            2 * p * (1 - p) * (2.8 / effect) ** 2
        )  # 80 % power, two-sided 5 %, unpaired: cautious
        add(
            "enough tasks to see the effect",
            "ok" if planned >= tasks else "warn",
            f"{planned} planned",
            f"about {tasks} for {effect:.0%}",
        )
        best = max(sum(r["right"] for r in rows) / len(rows) for rows in arms.values())
        add(
            "room for the effect",
            "ok" if best + effect <= 1 else "warn",
            f"best arm at {best:.0%}",
            f"{1 - effect:.0%} or less",
        )
    states = {c["state"] for c in checks}
    verdict = "stop" if "stop" in states else "more" if "more" in states else "go"
    return {
        "verdict": verdict,
        "checks": checks,
        "blocking": [c["check"] for c in checks if c["state"] in ("stop", "more")],
        "invalid_answers_allowed_per_arm": allowed(planned, limit),
        "expected_tokens": total,
        "assumptions": [
            "the sample is drawn from the tasks to come",
            "the skills listed are those the experiment relies on",
            "each check is read alone: with many checks, some alarms are false",
        ],
    }  # fmt: skip


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
