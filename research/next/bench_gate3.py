"""Adaptive Gate against REUSE (Sun et al., September 2026), the closest published rule. python bench_gate3.py

Both promise that no promotion of the whole run is false, with the same feedback of one bit. Only the split of the risk
differs. REUSE also returns a running lower bound of the progress, for a share of the risk: it is not used here, so its
promotion test gets the full risk. SYNTHETIC streams with known effects, then REAL recorded agents.
"""

import random
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from common import engine, outcomes, save

E = engine("adaptive_gate")
SEED, ALPHA, RULES = 730017, 0.05, ("gap", "rounds", "both")
STREAMS = {  # chance that a candidate is better by 15 points, equal, or worse by 5
    "one_good_in_five": (1, 3, 1),
    "one_good_in_two": (5, 3, 2),
    "one_good_in_twenty": (1, 15, 4),
}


def world(job):
    name, rounds, _ = job
    out = {}
    for rule in RULES:
        rng = random.Random(f"{SEED}{job}")  # same world for each rule
        rate, false, good = 0.2, 0, 0
        gate = E.Gate([int(rng.random() < rate) for _ in range(400)], ALPHA, allocation=rule)
        for _ in range(rounds):
            step = rng.choices((0.15, 0, -0.05), STREAMS[name])[0]
            p = min(0.95, max(0.05, rate + step))
            if gate.submit([int(rng.random() < p) for _ in range(400)]):
                false += p <= rate
                good += p > rate
                rate = p
        out[rule] = (false > 0, good, rate)
    return out


def real(rng, orders=300):
    group = [r["truth"] for n, r in outcomes().items() if "telecom" in n]
    seen = [[int(t[0]) for t in g] for g in group]
    held = [mean(int(c) for t in g for c in t[1:]) for g in group]
    out = {r: [0.0, 0] for r in RULES}
    for _ in range(orders):
        order = rng.sample(range(len(group)), len(group))
        for r in RULES:
            gate, current = E.Gate(seen[order[0]], ALPHA, allocation=r), order[0]
            for k in order[1:]:
                if gate.submit(seen[k]):
                    out[r][1] += held[k] <= held[current]
                    current = k
            out[r][0] += held[current]
    return {
        r: {
            "held_out_rate_at_the_end": round(a / orders, 4),
            "harmful_promotions": round(b / orders, 4),
        }
        for r, (a, b) in out.items()
    }


def crossover():
    """Exact: evenly spaced deserved promotions. First number of promotions where REUSE keeps the larger level."""
    out = {}
    for spacing in (1, 2, 5, 10, 20, 50):
        gates = {r: E.Gate([0], ALPHA, allocation=r) for r in RULES}
        first = None
        for p in range(1, 41):
            for gate in gates.values():  # as if the last of `spacing` candidates was promoted
                for i in range(spacing):
                    handed = gate.share * E.weight(gate.gap + 1)
                    gate.gap, gate.round = gate.gap + 1, gate.round + 1
                    if i == spacing - 1:
                        gate.share, gate.gap, gate.promotions = handed, 0, p
            if first is None and gates["rounds"].level() > gates["gap"].level():
                first = p
        out[f"one promotion every {spacing}"] = {
            "promotions_before_reuse_has_the_larger_level": first
        }
    return out


if __name__ == "__main__":
    result = {}
    with ProcessPoolExecutor(5) as pool:
        for name in STREAMS:
            for rounds in (20, 100):
                got = list(pool.map(world, [(name, rounds, s) for s in range(200)], chunksize=10))
                result[f"{name}, {rounds} candidates"] = {
                    r: {
                        "runs_with_a_false_promotion": round(mean(g[r][0] for g in got), 4),
                        "true_promotions": round(mean(g[r][1] for g in got), 3),
                        "true_rate_at_the_end": round(mean(g[r][2] for g in got), 4),
                    }
                    for r in RULES
                }
    save(
        "s3_gate",
        {
            "alpha": ALPHA,
            "crossover": crossover(),
            "synthetic": result,
            "real": real(random.Random(SEED)),
        },
    )
