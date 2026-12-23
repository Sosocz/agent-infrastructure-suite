"""Deterministic synthetic datasets and independent oracles. No customer data."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from graphlib import TopologicalSorter
from hashlib import sha256

from backend.engines import (
    contract,
    coverage,
    datasets,
    economics,
    experiments,
    failures,
    knowledge,
    transfers,
    trust,
)


@dataclass(frozen=True)
class Case:
    checksum: str
    run: Callable
    reference: Callable


def case(data, run, reference):
    blob = json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    return Case(sha256(blob).hexdigest(), run, reference)


def recursive_tree(data, width=64):
    leaves = [data[start : start + width] for start in range(0, len(data), width)]

    def root(seq):
        if len(seq) == 1:
            return sha256(b"\x00" + seq[0]).digest()
        k = 1 << ((len(seq) - 1).bit_length() - 1)
        return sha256(b"\x01" + root(seq[:k]) + root(seq[k:])).digest()

    return sha256(data).hexdigest(), root(leaves).hex()


def suite(n: int) -> dict[str, Case]:
    if not 10 <= n <= 100000:
        raise ValueError("size_out_of_range")
    weights = {str(i): 1 + i % 7 for i in range(n)}
    obs = [{"item": k, "status": "success", "sha256": "a" * 64} for k in weights if int(k) % 10]
    obs += obs[::9]
    claims = [{"item": k, "status": "success"} for k in weights]
    work = [("observer", obs), ("agent", claims)]

    def covered():
        result = coverage.coverage(weights, work)
        return result["done_weight"], result["missing"]

    def intersection():
        verified = {r["item"] for r in obs}
        return sum(v for k, v in weights.items() if k in verified), [
            k for k in weights if k not in verified
        ]

    ratios = [(10**18 - i % 5, 10**18) for i in range(n)]

    def accepted():
        return sum(
            not contract.verdict(
                {"minimum_coverage": "1"},
                done=a,
                total=b,
                elapsed=timedelta(),
                bill=0,
                settled=True,
                reviewed=False,
                formats=set(),
            )
            for a, b in ratios
        )

    charges = [
        {
            "charge_id": str(i),
            "category": "tool",
            "amount_micros": i + 1,
            "attempt": str(i // 3),
            "model": "m",
            "outcome": "failed" if i % 5 == 0 else "success",
            "basis": "billed",
        }
        for i in range(n)
    ]
    charges += [c | {"basis": "estimated", "amount_micros": 3} for c in charges[::2]]
    charges += charges[:n:4]

    def reconciled():
        unique = {c["charge_id"]: c["amount_micros"] for c in charges if c["basis"] == "billed"}
        return sum(unique.values())

    cases = [
        {
            "id": str(i),
            "environment": "e1" if i % 2 else "e2",
            "task": "pdf json" if i % 3 else "pdf json missing",
        }
        for i in range(n)
    ]

    def retrieval():
        return [r["id"] for r in failures.search(cases, "pdf json", "e1")]

    def exhaustive():
        query = {"pdf", "json"}
        scored = []
        for c in cases:
            if c["environment"] == "e1":
                words = set(c["task"].split())
                scored.append((-len(words & query) / len(words | query), c["id"]))
        return [id for _, id in sorted(scored)[:10]]

    raw = bytes(range(64)) * n

    def merkle():
        r = datasets.fingerprint(raw, chunk_size=64)
        return r["sha256"], r["merkle_root"]

    graph = {str(i): [str(i - 1)] if i else [] for i in range(n)}
    done = list(graph)[: n // 2]
    base = list(range(n))
    measured = [i + int(i % 11 == 0) for i in base]
    ages = list(range(n))
    t = datetime(2026, 1, 1, tzinfo=UTC)

    def fresh():
        return sum(knowledge.status(t, t + timedelta(seconds=i), n // 2)["usable"] for i in ages)

    checks = {str(i): False if i == n - 1 else None if i % 2 else True for i in range(n)}

    def mandatory():
        return (
            "reject"
            if False in checks.values()
            else "unknown"
            if None in checks.values()
            else "accept"
        )

    return {
        "coverage": case([weights, work], covered, intersection),
        "contract": case(ratios, accepted, lambda: sum(Fraction(a, b) >= 1 for a, b in ratios)),
        "economics": case(charges, lambda: economics.costs(charges)["total_micros"], reconciled),
        "failures": case(cases, retrieval, exhaustive),
        "datasets": case([n, sha256(raw).hexdigest()], merkle, lambda: recursive_tree(raw)),
        "transfers": case(
            [graph, done],
            lambda: transfers.plan(graph, done)["remaining"],
            lambda: list(TopologicalSorter(graph).static_order())[len(done) :],
        ),
        "experiments": case(
            [base, measured],
            lambda: experiments.compare(base, measured)["mismatches"],
            lambda: [i for i in range(n) if base[i] != measured[i]],
        ),
        "knowledge": case(ages, fresh, lambda: sum(a < n // 2 for a in ages)),
        "trust": case(checks, lambda: trust.assess(checks)["decision"], mandatory),
    }
