"""T46. Finite, deterministic checks. No simulator of asynchronous consensus."""

import json
from collections import Counter
from itertools import combinations, product
from math import log2
from random import Random

from backend.engines.transfers import plan


def quorum(n, faults, size):
    if not (all(type(v) is int for v in (n, faults, size)) and 1 <= size <= n and 0 <= faults <= n):
        raise ValueError("invalid threshold")
    return 2 * size > n + faults, size <= n - faults


def vote_counts(triple):
    """Integer counts over 100 observations for an exchangeable triple of errors."""
    if triple not in (0, 1):
        raise ValueError("use an endpoint")
    per_pattern = [73 - triple, 8 + triple, 1 - triple, triple]
    return {x: per_pattern[sum(x)] for x in product((0, 1), repeat=3)}


def information(indices):
    """I(selected input bits, XOR), uniform independent inputs."""
    xy = list(product((0, 1), repeat=2))
    counts = Counter((tuple(row[i] for i in indices), row[0] ^ row[1]) for row in xy)
    inputs = Counter(tuple(row[i] for i in indices) for row in xy)
    return sum(c / 4 * log2(2 * c / inputs[key]) for (key, _), c in counts.items())


def context_cases():
    """Enumerate possible retained subsets. Require all pending tasks, no recomputation."""
    rng = Random(460)
    minimal = last_ok = kept = complete = subsets = 0
    for _ in range(500):
        graph = {str(i): [str(p) for p in range(i) if rng.random() < 0.25] for i in range(9)}
        split = rng.randint(1, 7)
        done, pending = list(graph)[:split], list(graph)[split:]
        frontier = set(plan(graph, done)["required_results"])

        def sufficient(saved, pending=pending, graph=graph):
            available = set(saved)
            for task in pending:
                if set(graph[task]) <= available:
                    available.add(task)
            return set(pending) <= available

        feasible = []
        for n in range(split + 1):
            for subset in combinations(done, n):
                subsets += 1
                if sufficient(subset):
                    feasible.append(set(subset))
        minimal += feasible[0] == frontier and all(frontier <= s for s in feasible)
        last_ok += sufficient(done[split - len(frontier) :])
        kept += len(frontier)
        complete += len(done)
    return {
        "graphs": 500,
        "subsets_checked": subsets,
        "minimal": minimal,
        "last_k_sufficient": last_ok,
        "retained": kept,
        "all_completed": complete,
    }


def run():
    tested = pairs = 0
    for n in range(1, 9):
        for size in range(1, n + 1):
            groups = list(map(set, combinations(range(n), size)))
            overlap = min(len(x & y) for x in groups for y in groups)
            pairs += len(groups) ** 2
            for faults in range(n + 1):
                safe = overlap > faults
                available = any(s.isdisjoint(range(faults)) for s in groups)
                if quorum(n, faults, size) != (safe, available):
                    raise AssertionError((n, faults, size))
                tested += 1
    return {
        "threshold_cases": tested,
        "ordered_pairs": pairs,
        "xor_bits": [information(k) for k in [(0,), (1,), (0, 1)]],
        "majority_errors_per_100": [
            sum(c for v, c in vote_counts(t).items() if sum(v) >= 2) for t in (0, 1)
        ],
        "context": context_cases(),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
