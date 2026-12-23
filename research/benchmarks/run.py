"""Measure in-process projections separately from API and database latencies."""

import gc
import json
import platform
import tracemalloc
from argparse import ArgumentParser
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from backend.engines import ENGINE_VERSION
from research.datasets.workloads import Case, suite


def memory(fn):
    gc.collect()
    tracemalloc.start()
    try:
        fn()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def measure(case: Case, repeats: int):
    functions = {"engine": case.run, "reference": case.reference}
    expected = case.reference()
    if case.run() != expected:
        raise ValueError("divergent reference")
    times = {name: [] for name in functions}
    for i in range(repeats):
        for name in list(functions) if i % 2 == 0 else list(reversed(functions)):
            start = perf_counter_ns()
            value = functions[name]()
            elapsed = perf_counter_ns() - start
            if value != expected:
                raise ValueError("divergent result")
            times[name].append(elapsed)
            del value
    result = {"checksum": case.checksum}
    for name, samples in times.items():
        result[name] = {
            "p50_ns": median(samples),
            "p95_ns": sorted(samples)[ceil(0.95 * repeats) - 1],
            "peak_bytes": memory(functions[name]),
            "samples_ns": samples,
        }
    return result


def main():
    parser = ArgumentParser()
    parser.add_argument("--sizes", type=int, nargs="+", default=[100, 1000, 10000])
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 3 <= args.repeats <= 1000:
        parser.error("Use 3 to 1000 repeats")
    meta = {
        "engine": ENGINE_VERSION,
        "python": platform.python_version(),
        "system": platform.system(),
        "machine": platform.machine(),
        "repeats": args.repeats,
    }
    runs = {}
    for n in args.sizes:
        runs[str(n)] = {name: measure(case, args.repeats) for name, case in suite(n).items()}
    report = json.dumps({"metadata": meta, "runs": runs}, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(report, encoding="utf-8")
    else:
        print(report)


if __name__ == "__main__":
    main()
