"""Compare adaptive Bayesian lookahead with classical greedy information policies."""

import json
from fractions import Fraction
from math import exp
from pathlib import Path
from statistics import median
from time import perf_counter

from backend.engines.psychometrics import AdaptiveTest, adaptive_test, probabilities


def fisher(spec):
    table = probabilities(spec)
    theta = tuple(Fraction(a.ability_milli, 1000) for a in spec.prior)
    initial = tuple(Fraction(a.weight, sum(p.weight for p in spec.prior)) for a in spec.prior)

    def variance(mass):
        mean = sum(p * x for p, x in zip(mass, theta, strict=True))
        return sum(p * (x - mean) ** 2 for p, x in zip(mass, theta, strict=True))

    def recurse(mass, names, budget, horizon):
        affordable = [name for name in names if spec.items[name].cost <= budget]
        if not horizon or not affordable:
            return variance(mass)
        mean = float(sum(p * x for p, x in zip(mass, theta, strict=True)))

        def score(name):
            item = spec.items[name]
            a = item.discrimination_milli / 1000
            p = 1 / (1 + exp(-a * (mean - item.difficulty_milli / 1000)))
            return a * a * p * (1 - p)

        name = max(affordable, key=score)
        rest = [n for n in names if n != name]
        value = Fraction(0)
        for outcome in (False, True):
            joint = tuple(
                m * Fraction(p if outcome else 1_000_000 - p, 1_000_000)
                for m, p in zip(mass, table[name], strict=True)
            )
            probability = sum(joint)
            posterior = tuple(m / probability for m in joint)
            value += probability * recurse(
                posterior, rest, budget - spec.items[name].cost, horizon - 1
            )
        return value

    return recurse(initial, sorted(spec.items), spec.budget, spec.horizon)


def main():
    rows = []
    for size in (8, 12, 16):
        prior = [{"ability_milli": i * 500, "weight": 1} for i in range(-8, 9)]
        items = {
            f"q{i}": {
                "kind": "2pl",
                "difficulty_milli": -3000 + 500 * i,
                "discrimination_milli": 1000 + 100 * (i % 3),
                "cost": 1 + i % 3,
            }
            for i in range(size)
        }
        spec = AdaptiveTest(unit="units", prior=prior, items=items, budget=5, horizon=4)
        expected = adaptive_test(spec)
        greedy_fisher = fisher(spec)
        assert expected["status"] == "optimal"
        exact = Fraction(expected["expected_terminal_variance"])
        mepv = Fraction(expected["greedy_terminal_variance"])
        assert exact <= min(mepv, greedy_fisher)
        timings = {"lookahead_and_mepv": [], "fisher": []}
        for i in range(7):
            order = [("lookahead_and_mepv", adaptive_test), ("fisher", fisher)]
            if i % 2:
                order.reverse()
            for label, fn in order:
                start = perf_counter()
                got = fn(spec)
                timings[label].append(perf_counter() - start)
                assert (
                    Fraction(got["expected_terminal_variance"]) if isinstance(got, dict) else got
                ) == (exact if label == "lookahead_and_mepv" else greedy_fisher)
        rows.append(
            {
                "items": size,
                "grid_points": 17,
                "budget": 5,
                "horizon": 4,
                "states": expected["states"],
                "lookahead_variance": str(exact),
                "mepv_variance": str(mepv),
                "fisher_variance": str(greedy_fisher),
                "relative_gain_vs_mepv": float(1 - exact / mepv),
                "relative_gain_vs_fisher": float(1 - exact / greedy_fisher),
                "seconds": timings,
            }
        )
        print(
            size,
            "variance",
            round(float(exact), 4),
            round(float(mepv), 4),
            round(float(greedy_fisher), 4),
            "lookahead seconds",
            round(median(timings["lookahead_and_mepv"]), 4),
        )
    output = Path(__file__).with_name("results") / "psychometrics-t87.json"
    output.write_text(
        json.dumps(
            {
                "scope": "synthetic model-based variance, not measured capability accuracy",
                "warmup_pairs": 1,
                "timed_pairs": 7,
                "cases": rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
