"""Compare Collective Pulse advice with simple label aggregation on frozen synthetic regimes."""

import argparse
import json
from pathlib import Path
from random import Random
from time import perf_counter_ns, process_time_ns

from backend.engines.pulse_collective import estimate
from scripts.bench_t78 import rss

CLASSES = ("a", "b", "c")
ITEMS = 256
SEEDS = range(2500, 2512)


def collect(seed, kind):
    rng = Random(seed)
    population = rng.choices(CLASSES, weights=(2, 1, 1), k=ITEMS)
    rows = {}
    for i, correct in enumerate(population):
        alternatives = tuple(c for c in CLASSES if c != correct)
        case = {
            label: correct if rng.random() < accuracy else rng.choice(alternatives)
            for label, accuracy in (("x", 0.92), ("y", 0.85), ("z", 0.73), ("w", 0.60))
        }
        if kind == "shared":
            case.update(copy1=case["w"], copy2=case["w"], copy3=case["w"])
        elif kind == "asymmetric":
            case["v"] = "a" if rng.random() < 0.8 else correct
        rows[i] = case
    return population, rows


def score(population, predictions):
    return sum(a == b for a, b in zip(population, predictions, strict=True)) / ITEMS


def run_case(seed, kind):
    population, answers = collect(seed, kind)
    start_cpu, start = process_time_ns(), perf_counter_ns()
    model = estimate(answers, list(CLASSES), iterations=64)
    fit_cpu_ms = (process_time_ns() - start_cpu) / 1e6
    fit_ms = (perf_counter_ns() - start) / 1e6
    start_cpu, start = process_time_ns(), perf_counter_ns()
    majority = []
    for votes in answers.values():
        counts = dict.fromkeys(CLASSES, 0)
        for vote in votes.values():
            counts[vote] += 1
        majority.append(max(CLASSES, key=counts.__getitem__))
    majority_cpu_ms = (process_time_ns() - start_cpu) / 1e6
    majority_ms = (perf_counter_ns() - start) / 1e6
    assert not model["counts_as_verified"] and not model["can_execute"]
    return {
        "seed": seed,
        "accuracy_em": score(population, model["items"].values()),
        "accuracy_majority": score(population, majority),
        "accuracy_known_reference": score(population, (row["x"] for row in answers.values())),
        "symmetric_noise_diagnostic_flags": sorted(
            a for a, diagnostics in model["dependence_warning"].items() if diagnostics["flagged"]
        ),
        "em_wall_ms": fit_ms,
        "em_cpu_ms": fit_cpu_ms,
        "majority_wall_ms": majority_ms,
        "majority_cpu_ms": majority_cpu_ms,
        "process_rss_bytes": rss(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = {
        "scope": "synthetic labels; uneven class frequencies; no network, SQL, external cost or LLM usage",
        "items_per_run": ITEMS,
        "iterations_limit": 64,
        "known_reference": "simulator's highest accuracy individual, chosen with foreknowledge",
        "cases": {
            kind: [run_case(seed, kind) for seed in SEEDS]
            for kind in ("independent", "shared", "asymmetric")
        },
    }
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)


if __name__ == "__main__":
    main()
