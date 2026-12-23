"""Which agent to try next, once the previous ones have failed.

Several agents can attempt the same task and a check says whether an attempt succeeded. The plan is a fixed order of
attempts, stopped at the first success. Greedy: at each rank, the attempt that solves the most still unsolved tasks per
unit of cost, on the log. This is a pipelined set cover: with known success rates, the mean cost paid until the last
success is within a factor 4 of the best plan (Feige, Lovasz and Tetali 2004; Streeter and Golovin 2008).

What matters is not how good an agent is but how good it is on what the others fail. Rates per task are smoothed towards
the mean of the agent, because a task seen five times does not reveal its true rate.
"""

import json
import sys

PRIOR = 0.5  # weight, in trials, of the mean of the agent when a rate per task is estimated


def rates(log):
    """{agent: {task: smoothed success rate}} and {agent: mean cost} from rows {agent, task, y, cost}."""
    cells, costs = {}, {}
    for r in log:
        cells.setdefault(r["agent"], {}).setdefault(r["task"], []).append(r["y"])
        costs.setdefault(r["agent"], []).append(r.get("cost", 1.0))
    out = {}
    for agent, by in cells.items():
        mean = sum(sum(v) for v in by.values()) / sum(len(v) for v in by.values())
        out[agent] = {t: (sum(v) + PRIOR * mean) / (len(v) + PRIOR) for t, v in by.items()}
    return out, {a: sum(c) / len(c) for a, c in costs.items()}


def plan(rate, cost, attempts):
    """Greedy order. Only tasks seen by every agent count."""
    tasks = sorted(set.intersection(*(set(r) for r in rate.values())))
    if not tasks:
        raise ValueError("no task was tried by every agent")
    left, order, steps, paid = dict.fromkeys(tasks, 1.0), [], [], 0.0
    for _ in range(attempts):
        gain = {a: sum(left[t] * r[t] for t in tasks) / len(tasks) for a, r in rate.items()}
        best = max(sorted(rate), key=lambda a: gain[a] / cost[a])
        failing = sum(left.values()) / len(tasks)
        if gain[best] < 1e-12:  # everything is solved, or nobody solves the rest
            break
        paid += failing * cost[best]
        left = {t: left[t] * (1 - rate[best][t]) for t in tasks}
        order.append(best)
        steps.append({
            "agent": best,
            "success_after_the_failures": round(gain[best] / failing, 4),
            "solved_so_far": round(1 - sum(left.values()) / len(tasks), 4),
            "cost_per_solved_task": round(paid / (1 - sum(left.values()) / len(tasks)), 4),
        })  # fmt: skip
    return order, steps


def judge(rows, order):
    """Plain replay on other tasks: mean solved and cost, each attempt being the mean of the trials of that agent."""
    rate, cost = rates(rows)
    tasks = sorted(set.intersection(*(set(rate[a]) for a in order)))
    solved = paid = 0.0
    for t in tasks:
        left = 1.0
        for a in order:
            paid += left * cost[a]
            left *= 1 - rate[a][t]
        solved += 1 - left
    return solved / len(tasks), paid / max(solved, 1e-9)


def run(payload):
    log, attempts = payload["log"], int(payload["attempts"])
    if not 1 <= attempts <= 10:
        raise ValueError("attempts must be between 1 and 10")
    if any(r["y"] not in (0, 1) or r.get("cost", 1.0) <= 0 for r in log):
        raise ValueError("y must be 0 or 1 and costs positive")
    rate, cost = rates(log)
    order, steps = plan(rate, cost, attempts)
    tasks = sorted({r["task"] for r in log})
    fair = {}
    if len(tasks) >= 4:  # learned on one half of the tasks, judged on the other, both ways
        halves = [set(tasks[::2]), set(tasks[1::2])]
        alone = max(sorted(rate), key=lambda a: sum(rate[a].values()) / len(rate[a]))
        scores = []
        for learn, other in (halves, halves[::-1]):
            r, c = rates([x for x in log if x["task"] in learn])
            chosen = plan(r, c, attempts)[0]
            held = [x for x in log if x["task"] in other]
            scores.append((judge(held, chosen), judge(held, [alone] * attempts)))
        fair = {
            "solved_on_tasks_never_seen": round(sum(s[0][0] for s in scores) / 2, 4),
            "retrying_the_best_agent": round(sum(s[1][0] for s in scores) / 2, 4),
        }
    return {
        "order": order,
        "steps": steps,
        "fair_estimate": fair,
        "assumptions": [
            "a check tells success from failure after each attempt",
            "attempts on one task are independent once the task is fixed",
            "the tasks to come resemble those of the log",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
