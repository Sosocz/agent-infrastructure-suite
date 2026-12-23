"""Synthetic prequential forecasts against fixed classic online baselines."""

import json
from collections import defaultdict, deque
from math import fsum, log
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter

from backend.engines.pulse_prediction import Prediction, predict


def stream(scenario, seed):
    rng = Random(seed)
    rows = []
    for i in range(512):
        group = rng.choice(["a", "b"])
        irrelevant = rng.choice(["x", "y", "z"])
        if scenario == "stationary":
            rate = 0.2
        elif scenario == "group_effect":
            rate = 0.1 if group == "a" else 0.8
        else:
            rate = 0.1 if i < 256 else 0.8
        rows.append(
            {
                "unit": f"m{i}",
                "signals": {"group": group, "noise": irrelevant},
                "failed": rng.random() < rate,
            }
        )
    return rows


def classical(rows, method):
    p = 0.5
    windows = defaultdict(lambda: deque(maxlen=32))
    loss, brier = [], []
    for row in rows:
        y = int(row["failed"])
        if method != "ewma":
            bucket = windows[row["signals"]["group"] if method == "group_window" else "global"]
            p = (sum(bucket) + 0.5) / (len(bucket) + 1)
        loss.append(-log(p if y else 1 - p))
        brier.append((p - y) ** 2)
        if method == "ewma":
            p = 0.9 * p + 0.1 * y
        else:
            bucket.append(y)
    return {"log_loss_nats": fsum(loss), "mean_brier": fsum(brier) / len(rows)}


def main():
    results = {}
    for scenario in ("stationary", "group_effect", "abrupt_shift"):
        trials = []
        for seed in range(10):
            rows = stream(scenario, 7839 + seed)
            spec = Prediction(features=["group", "noise"], history=rows)
            start = perf_counter()
            got = predict(spec)
            elapsed = perf_counter() - start
            expanding = predict(spec.model_copy(update={"window_size": None}))
            trials.append(
                {
                    "seed": 7839 + seed,
                    "mixture_log_loss": got["log_loss_nats"],
                    "mixture_brier": got["mean_brier"],
                    "expanding_only_log_loss": expanding["log_loss_nats"],
                    "experts": got["experts"],
                    "regret": got["regret_nats"],
                    "seconds": elapsed,
                    "baselines": {
                        name: classical(rows, name)
                        for name in ("ewma", "global_window", "group_window")
                    },
                }
            )
            assert got["regret_nats"] <= got["regret_upper_nats"] + 1e-10
        summary = {
            "mixture": median(t["mixture_log_loss"] for t in trials),
            "expanding_only": median(t["expanding_only_log_loss"] for t in trials),
            "global_kt": median(t["experts"]["global"]["log_loss_nats"] for t in trials),
            "best_expert": median(
                min(e["log_loss_nats"] for e in t["experts"].values()) for t in trials
            ),
        }
        summary.update(
            {
                name: median(t["baselines"][name]["log_loss_nats"] for t in trials)
                for name in ("ewma", "global_window", "group_window")
            }
        )
        results[scenario] = {"median_log_loss_nats": summary, "trials": trials}
        print(scenario, {k: round(v, 2) for k, v in summary.items()})
    output = Path(__file__).with_name("results") / "pulse-prediction-t86.json"
    output.write_text(
        json.dumps(
            {"scope": "synthetic prequential binary histories only", "results": results}, indent=2
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
