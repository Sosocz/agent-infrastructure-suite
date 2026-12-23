"""Synthetic adaptive stopping compared with fixed and fixed-order anytime plans."""

import json
from collections import Counter
from fractions import Fraction
from functools import cache
from pathlib import Path
from random import Random
from statistics import mean

from backend.engines.pulse_mission import Mission, evaluate_mission, measure

HORIZON = 32


def main():
    spec = Mission(
        request_id="bench",
        mission_sha256="a" * 64,
        target_ppm=500000,
        risk_ppm=100000,
        budget=3 * HORIZON,
        unit="units",
        requirements={
            k: {
                "trial_id": "b" * 64,
                "arm": "m",
                "stratum": k,
                "minimum_ppm": 0,
                "unit_cost": i + 1,
            }
            for i, k in enumerate(("a", "b"))
        },
    )
    probe_spec = Mission.model_validate(
        spec.model_dump()
        | {
            "probe_model": {
                "prior": [
                    {"ability_milli": -1000, "weight": 1},
                    {"ability_milli": 1000, "weight": 1},
                ],
                "success_ppm": {"a": [200000, 950000], "b": [500000, 950000]},
            }
        }
    )

    @cache
    def cell(n, s):
        return measure(["success"] * s + ["failure"] * (n - s), Fraction(50000), HORIZON)

    @cache
    def result(state, probe=False):
        return evaluate_mission(
            probe_spec if probe else spec,
            {"a": cell(state[0], state[1]), "b": cell(state[2], state[3])},
            Fraction(100000),
        )

    def run(streams, method):
        if method == "fixed":
            state = (HORIZON, sum(streams[0]), HORIZON, sum(streams[1]))
            return result(state), 2 * HORIZON
        state = [0, 0, 0, 0]
        step = 0
        while True:
            got = result(tuple(state), method == "adaptive_probe")
            if got["decision"] != "continue":
                return got, step
            if method in ("adaptive", "adaptive_probe"):
                chosen = 0 if got["next_cell"] == "a" else 1
            else:
                # Fixed order but use the same anytime stopping condition.
                chosen = step % 2
                if state[2 * chosen] == HORIZON or chosen + 1 > got["remaining"]:
                    chosen = 1 - chosen
            value = streams[chosen][state[2 * chosen]]
            state[2 * chosen] += 1
            state[2 * chosen + 1] += value
            step += 1

    scenarios = {"strong": (0.98, 0.98), "weak": (0.15, 0.95), "border": (0.7, 0.9)}
    output = {}
    for label, probs in scenarios.items():
        raw = {
            method: [] for method in ("fixed", "fixed_order_anytime", "adaptive", "adaptive_probe")
        }
        for seed in range(100):
            rng = Random(8900 + seed)
            streams = [[rng.random() < p for _ in range(HORIZON)] for p in probs]
            for method, records in raw.items():
                got, units = run(streams, method)
                records.append(
                    {
                        "seed": 8900 + seed,
                        "status": got["decision"],
                        "cost": got["spent"],
                        "units": units,
                    }
                )
        summaries = {}
        for method, rows in raw.items():
            counts = Counter(r["status"] for r in rows)
            summaries[method] = {
                "decisions": dict(counts),
                "mean_cost": mean(r["cost"] for r in rows),
                "mean_units": mean(r["units"] for r in rows),
                "wrong_decisions_under_simulated_independence": sum(
                    (r["status"] == "qualified" and probs[0] * probs[1] < 0.5)
                    or (r["status"] == "below_target" and probs[0] * probs[1] >= 0.5)
                    for r in rows
                ),
            }
        print(label, summaries)
        output[label] = {"true_probabilities": probs, "summary": summaries, "trials": raw}
    path = Path(__file__).with_name("results") / "pulse-mission-t89.json"
    path.write_text(
        json.dumps(
            {
                "scope": "synthetic two-cell conditional Bernoulli streams; frozen risk and costs; same draws across policies",
                "results": output,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
