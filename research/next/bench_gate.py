"""Adaptive promotion. REAL tau2-bench outcomes first, then SYNTHETIC attack, power and counter-examples.

Rules compared:
  greedy      promote when the score is higher (what a loop keeping its best score does)
  ladder      promote when the gain exceeds one paired standard error (parameter-free Ladder, Blum and Hardt 2015)
  bonferroni  sign test at alpha / 200, declared for 200 comparisons. Invalid in theory once choices depend on bits
  gate        this engine, no horizon
  gate_200    this engine, at most 200 candidates between promotions
"""

import random
from math import sqrt
from statistics import mean, stdev

from common import engine, outcomes, save

E = engine("adaptive_gate")
ALPHA = 0.05


class Rule:
    def __init__(self, name, incumbent):
        self.name, self.incumbent = name, list(incumbent)
        self.gate = (
            E.Gate(incumbent, ALPHA, 200 if name == "gate_200" else None)
            if "gate" in name
            else None
        )

    def submit(self, c):
        if self.gate:
            ok = self.gate.submit(c)
        else:
            d = [x - y for x, y in zip(c, self.incumbent)]
            if self.name == "greedy":
                ok = sum(d) > 0
            elif self.name == "ladder":
                ok = mean(d) > stdev(d) / sqrt(len(d))
            else:
                ok = E.sign_p(sum(x > 0 for x in d), sum(x < 0 for x in d)) <= ALPHA / 200
        if ok:
            self.incumbent = list(c)
        return ok


RULES = ("greedy", "ladder", "bonferroni", "gate", "gate_200")


def real_same_agent():
    """Same agent, same tasks: two trials differ only by chance, no promotion is deserved. One stream per run and
    starting trial: the three other trials arrive as candidates."""
    out = {r: 0 for r in RULES}
    streams = 0
    for run in outcomes().values():
        trials = [[int(t[k]) for t in run["truth"]] for k in range(4)]
        for start in range(4):
            streams += 1
            for r in RULES:
                rule = Rule(r, trials[start])
                out[r] += any(rule.submit(trials[k]) for k in range(4) if k != start)
    gains = []
    for run in outcomes().values():
        scores = [mean(int(t[k]) for t in run["truth"]) for k in range(4)]
        gains.append(max(scores) - mean(scores))
    return {
        "streams": streams,
        "streams_with_false_promotion": out,
        "mean_gain_shown_by_best_of_4": round(mean(gains), 4),
        "max_gain_shown_by_best_of_4": round(max(gains), 4),
    }


def real_search(rng, orders=200):
    """Different agents in random order on the 114 telecom tasks. Selection sees trial 0. Judged on trials 1 to 3."""
    group = [r["truth"] for n, r in outcomes().items() if "telecom" in n]
    seen = [[int(t[0]) for t in g] for g in group]
    held = [mean(int(c) for t in g for c in t[1:]) for g in group]
    out = {r: [0, 0, 0.0, 0.0] for r in RULES}
    for _ in range(orders):
        order = rng.sample(range(len(group)), len(group))
        for r in RULES:
            rule, current = Rule(r, seen[order[0]]), order[0]
            for k in order[1:]:
                if rule.submit(seen[k]):
                    out[r][0] += 1
                    out[r][1] += held[k] <= held[current]
                    current = k
            out[r][2] += held[current]
            out[r][3] += mean(seen[current]) - held[current]
    return {
        "candidates": len(group),
        "best_possible": round(max(held), 4),
        "rules": {
            r: {
                "promotions": round(a / orders, 2),
                "harmful_promotions": round(b / orders, 3),
                "final_held_out_rate": round(c / orders, 4),
                "overstatement": round(d / orders, 4),
            }
            for r, (a, b, c, d) in out.items()
        },
    }


def attack(rng, worlds, tasks, rounds):
    """Candidates are coin flips: none is better than another. The attacker uses only the bits. It proposes the
    current incumbent with a few tasks redrawn, so accepted noise accumulates."""
    out = {r: [0, 0, 0.0] for r in RULES}
    for _ in range(worlds):
        start = [rng.getrandbits(1) for _ in range(tasks)]
        for r in RULES:
            rule, promoted = Rule(r, start), 0
            for _ in range(rounds):
                c = [rng.getrandbits(1) if rng.random() < 0.3 else x for x in rule.incumbent]
                promoted += rule.submit(c)
            out[r][0] += promoted > 0
            out[r][1] += promoted
            out[r][2] += mean(rule.incumbent) - mean(start)
    return {
        r: {
            "worlds_with_false_promotion": a,
            "false_promotions_per_world": round(b / worlds, 2),
            "fictitious_gain": round(c / worlds, 4),
        }
        for r, (a, b, c) in out.items()
    }


def power(rng, horizon, tasks, gain, position, repeats=300):
    """Useless candidates first, then one that repairs a share of the failures without breaking anything."""
    hits = 0
    for _ in range(repeats):
        base = [int(rng.random() < 0.6) for _ in range(tasks)]
        gate = E.Gate(base, ALPHA, horizon)
        gate.gap = position - 1
        hits += gate.submit([int(b or rng.random() < gain / 0.4) for b in base])
    return round(hits / repeats, 3)


def mixed(rng, worlds, tasks, rounds):
    """True effects known: candidates are really better by 15 points, equal, or worse, in random order. A promoted
    candidate counts as false when its success probability is not above that of the incumbent it replaced."""
    out = {r: [0, 0, 0.0] for r in RULES}
    for _ in range(worlds):
        uniforms = [rng.random() for _ in range(tasks)]
        state = rng.getstate()
        for r in RULES:
            rng.setstate(state)
            rate, false, good = 0.4, 0, 0
            rule = Rule(r, [int(u < rate) for u in uniforms])
            for _ in range(rounds):
                p = min(0.95, max(0.05, rate + rng.choice((0.15, 0, 0, 0, -0.05))))
                if rule.submit([int(rng.random() < p) for _ in range(tasks)]):
                    false += p <= rate
                    good += p > rate
                    rate = p
            out[r][0] += false > 0
            out[r][1] += good
            out[r][2] += rate
    return {
        r: {
            "worlds_with_false_promotion": round(a / worlds, 3),
            "true_promotions": round(b / worlds, 2),
            "final_true_rate": round(c / worlds, 4),
        }
        for r, (a, b, c) in out.items()
    }


def clustered(rng, families, size, repeats=2000):
    """Counter-example: tasks come in families that succeed or fail together. The sign test counts copies as proof."""
    copies = one = one_declared = 0
    for _ in range(repeats):
        a, b = ([rng.getrandbits(1) for _ in range(families)] for _ in range(2))
        copies += E.Gate([x for x in a for _ in range(size)]).submit(
            [x for x in b for _ in range(size)]
        )
        one += E.Gate(a).submit(b)
        units = [u for u in range(families) for _ in range(size)]
        one_declared += E.Gate([x for x in a for _ in range(size)], ALPHA, None, units).submit(
            [x for x in b for _ in range(size)]
        )
    return {
        "all_tasks": copies / repeats,
        "one_task_per_family": one / repeats,
        "units_declared": one_declared / repeats,
        "level_of_first_test": ALPHA / 2,
    }


def leaked(rng, tasks, repeats=200):
    """Counter-example: the optimiser reads the outcome of every private task and special-cases the failures."""
    return mean(
        E.Gate(base := [rng.getrandbits(1) for _ in range(tasks)]).submit([1] * len(base))
        for _ in range(repeats)
    )


def main():
    rng = random.Random(20261223)
    grid = [(n, g, i) for n in (100, 400) for g in (0.05, 0.10) for i in (1, 10, 100)]
    save(
        "adaptive_gate",
        {
            "real_same_agent": real_same_agent(),
            "real_search_among_agents": real_search(rng),
            "synthetic_attack_400_tasks_200_candidates": {"worlds": 60} | attack(rng, 60, 400, 200),
            "synthetic_mixed_stream_400_tasks_40_candidates": {"worlds": 200}
            | mixed(rng, 200, 400, 40),
            "synthetic_detection_rate": {
                f"tasks={n},gain={g},position={i}": {
                    "gate": power(rng, None, n, g, i),
                    "gate_200": power(rng, 200, n, g, i),
                }
                for n, g, i in grid
            },
            "counter_example_families_of_5": clustered(rng, 40, 5),
            "counter_example_leaked_tasks_false_promotion_rate": leaked(rng, 100),
        },
    )


if __name__ == "__main__":
    main()
