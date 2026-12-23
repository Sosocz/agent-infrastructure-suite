"""Replay stored model outputs. No inference and no execution of code in the archive."""

import json
import sys
from hashlib import sha256
from itertools import combinations
from math import exp
from pathlib import Path
from statistics import mean
from zipfile import ZipFile

from backend.engines.pulse import summarize
from research.commercial.exp2 import classical

ARCHIVE = "807beabac501cd10a3ee1a5748cd2fb9e953c1b3edb62bad420012c10478d412"


def score(row):
    logits = row["logits"]
    index = max(range(4), key=logits.__getitem__)
    if "ABCD"[index] != row["picked"] or (row["picked"] == row["expected"]) != row["correct"]:
        raise ValueError("inconsistent prediction")
    return 1 / sum(exp(x - max(logits)) for x in logits)


def measure(rows, reference):
    results = [r["correct"] for r in rows]
    predictions = [score(r) for r in rows]
    n = len(rows)
    wins = [i for i in range(n) if results[i]]
    losses = sorted(set(range(n)) - set(wins))
    auc = [
        int(predictions[i] > predictions[j]) + 0.5 * (predictions[i] == predictions[j])
        for i in wins
        for j in losses
    ]
    covered = 0
    known = 0
    cohort = {
        "items": {str(i): 1 for i in range(n)},
        "wait_seconds": 0,
        "target_ppm": 800000,
        "receipt": {"registered_at_us": 0},
    }
    # Includes outcome-dependent censoring, so no independence assumption on the missing data.
    for size in range(n + 1):
        for subset in combinations(range(n), size):
            cohort["events"] = [
                {
                    "item": str(i),
                    "outcome": "success" if results[i] else "failure",
                    "expires_at_us": 2,
                }
                for i in subset
            ]
            report = summarize(cohort, 1)
            if not report["success_min"] <= len(wins) <= report["success_max"]:
                raise AssertionError("excluded true count")
            if report["cohort_target"] != "indeterminate":
                known += 1
                if (report["cohort_target"] == "met") != (5 * len(wins) >= 4 * n):
                    raise AssertionError("incorrect cohort conclusion")
            covered += 1
    return {
        "population": n,
        "success": len(wins),
        "masks_checked": covered,
        "decisive_masks": known,
        "brier": round(mean((s - y) ** 2 for s, y in zip(predictions, results, strict=True)), 6),
        "constant_brier": round(mean((reference - y) ** 2 for y in results), 6),
        "auc": round(mean(auc), 6) if auc else None,
        "input_tokens": sum(r["input_tokens"] for r in rows),
    }


def run(path):
    if sha256(path.read_bytes()).hexdigest() != ARCHIVE:
        raise ValueError("unexpected archive")
    output = {"archive_sha256": ARCHIVE, "target_ppm": 800000, "new_model_requests": 0}
    with ZipFile(path) as archive:
        for name in ("smol-primary", "smol-repeat", "qwen-quick", "smol-quick"):
            rows = json.loads(archive.read("forced-choice/results/" + name + ".json"))["rows"]
            cal = [r for r in rows if r["condition"] == "clean" and r["split"] == "calibration"]
            reference = (sum(r["correct"] for r in cal) + 1) / (len(cal) + 2)
            for condition in sorted({r["condition"] for r in rows}):
                held = [r for r in rows if r["condition"] == condition and r["split"] == "holdout"]
                output[name + "/" + condition] = measure(held, reference)
    checks = classical.measure()
    output["verify_replay"] = {
        k: checks[k] for k in ("corpus_sha256", "sql_oracles_matched", "disagreements")
    }
    output["verify_replay"]["pairs"] = len(checks["rows"])
    output["verify_replay"]["accepted_unique"] = len(
        {r["task"] for r in checks["rows"] if r["verify"]["accept"]}
    )
    return output


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
