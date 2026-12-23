"""Run python -m research.commercial.audit-cost.run (no database or external service)."""
import json
import platform
import random
import time
from fractions import Fraction
from math import comb

from backend.engines.audit import ppr_certifies


def cdf(n, bad, draws, limit):
    numerator = sum(comb(bad, k) * comb(n - bad, draws - k)
                    for k in range(min(limit, draws, bad) + 1))
    return Fraction(numerator, comb(n, draws))


def design(n, tolerance, populations, alpha=Fraction(1, 20)):
    best = None
    for draws in range(1, n):
        cutoff = -1
        for k in range(tolerance + 1):
            if cdf(n, tolerance + 1, draws, k) > alpha:
                break
            cutoff = k
        if cutoff < 0:
            continue
        p = sum(cdf(n, bad, draws, cutoff) for bad in populations) / len(populations)
        proposal = (draws + (1 - p) * (n - draws), draws, cutoff)
        if best is None or proposal < best:
            best = proposal
    return best[1:]


def observe(labels, tolerance, method, look, cutoff):
    n = len(labels)
    bad = 0
    alpha = Fraction(1, 20)
    start = time.perf_counter_ns()
    for draws, label in enumerate(labels, 1):
        bad += label
        if method == "ais":
            state = ppr_certifies(n, tolerance, alpha, draws, bad)
            if state != "continue":
                accept = state in ("certified", "proved")
                break
        elif bad > tolerance or draws - bad >= n - tolerance or (draws == look and bad <= cutoff):
            accept = bad <= tolerance
            break
    return dict(reads=draws, accept=accept, ns=time.perf_counter_ns()-start)


def main():
    rng = random.Random(20261221)
    out = dict(python=platform.python_version(), platform=platform.platform(), rows=[], designs={})
    for n in (100, 300):
        tolerance = n // 10
        populations = [0, tolerance-1, tolerance, tolerance+1, 2*tolerance]
        start = time.perf_counter_ns()
        look, cutoff = design(n, tolerance, populations)
        out["designs"][n] = dict(look=look, cutoff=cutoff, setup_ns=time.perf_counter_ns()-start,
                                worst_null=str(cdf(n,tolerance+1,look,cutoff)))
        for bad in populations:
            for repeat in range(40):
                labels = [1]*bad + [0]*(n-bad)
                rng.shuffle(labels)
                order = ["ais", "classic"]
                rng.shuffle(order)
                row = dict(n=n, bad=bad, repeat=repeat, order=order, expected=bad<=tolerance)
                for method in order:
                    row[method] = observe(labels, tolerance, method, look, cutoff)
                out["rows"].append(row)
    return out


if __name__ == "__main__":
    print(json.dumps(main(), indent=1))
