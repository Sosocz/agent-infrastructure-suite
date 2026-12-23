"""Adaptive promotion. REAL A/A test on tau2-bench trials, then SYNTHETIC attack and power."""

import random
from statistics import mean

from common import engine, outcomes, save

E = engine("adaptive_gate")


def real_aa():
    """The same agent on the same tasks: two trials differ only by chance, no promotion is ever deserved."""
    naive = gate = pairs = 0
    gains = []
    for run in outcomes().values():
        trials = [[int(t[k]) for t in run["truth"]] for k in range(4)]
        scores = [mean(t) for t in trials]
        gains.append(max(scores) - mean(scores))
        for a in range(4):
            for b in range(4):
                if a != b:
                    pairs += 1
                    naive += scores[b] > scores[a]
                    gate += E.Gate(trials[a]).submit(trials[b])
    return {
        "pairs": pairs,
        "naive_false_promotions": naive,
        "gate_false_promotions": gate,
        "mean_gain_reported_by_best_of_4": round(mean(gains), 4),
        "max_gain_reported_by_best_of_4": round(max(gains), 4),
    }


def real_distinct():
    """Different agents on the same tasks. Reference: which one is better over all four trials."""
    by_domain = {}
    for name, run in outcomes().items():
        by_domain.setdefault(name.split("_")[1].split("-")[0], []).append(run["truth"])
    out = {
        "pairs_with_gap_over_10_points": 0,
        "gate_promotes": 0,
        "pairs_worse_or_equal": 0,
        "gate_wrong": 0,
    }
    for group in by_domain.values():
        for a in group:
            for b in group:
                if a is b:
                    continue
                gap = mean(c == "1" for t in b for c in t) - mean(c == "1" for t in a for c in t)
                promoted = E.Gate([int(t[0]) for t in a]).submit([int(t[0]) for t in b])
                if gap > 0.10:
                    out["pairs_with_gap_over_10_points"] += 1
                    out["gate_promotes"] += promoted
                elif gap <= 0:
                    out["pairs_worse_or_equal"] += 1
                    out["gate_wrong"] += promoted
    return out


def attack(rng, tasks, rounds):
    """Every candidate solves each task with probability 1/2, so no candidate is better than another. The optimiser
    sees scores, keeps those above 1/2 and returns their majority vote (Blum and Hardt, 2015). It also sends its
    candidates through a greedy "higher score wins" rule and through the gate."""
    first = [rng.getrandbits(1) for _ in range(tasks)]
    gate, best, naive = E.Gate(first), mean(first), 0
    kept = []
    for _ in range(rounds):
        c = [rng.getrandbits(1) for _ in range(tasks)]
        s = mean(c)
        if s > best:
            best, naive = s, naive + 1
        if s > 0.5:
            kept.append(c)
        gate.submit(c)
    vote = [int(2 * sum(col) > len(kept)) for col in zip(*kept)]
    return naive, gate.max - gate.left, mean(vote)


def power(rng, tasks, gain, position):
    """A candidate that repairs a share of failures arrives after position - 1 useless candidates."""
    base = [int(rng.random() < 0.6) for _ in range(tasks)]
    gate = E.Gate(base)
    gate.tests = position - 1
    return gate.submit([int(b or rng.random() < gain / 0.4) for b in base])


def main():
    rng = random.Random(20261223)
    runs = [attack(rng, 400, 200) for _ in range(60)]
    synthetic = {
        "worlds": len(runs),
        "greedy_worlds_with_false_promotion": sum(r[0] > 0 for r in runs),
        "greedy_mean_false_promotions": round(mean(r[0] for r in runs), 2),
        "gate_worlds_with_false_promotion": sum(r[1] > 0 for r in runs),
        "true_rate_of_every_candidate": 0.5,
        "score_claimed_by_reused_holdout": round(mean(r[2] for r in runs), 4),
    }
    detected = {
        f"tasks={n},gain={g},position={i}": mean(power(rng, n, g, i) for _ in range(300))
        for n in (100, 400)
        for g in (0.05, 0.10)
        for i in (1, 10, 100)
    }
    save(
        "adaptive_gate",
        {
            "real_same_agent": real_aa(),
            "real_distinct_agents": real_distinct(),
            "synthetic_attack": synthetic,
            "synthetic_detection_rate_repair_only": detected,
        },
    )


if __name__ == "__main__":
    main()
