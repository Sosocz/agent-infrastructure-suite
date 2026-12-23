"""Reproduce the exact comparison tables without a database or remote service."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random

import pytest
from ortools.sat.python import cp_model

from backend.engines import topology
from tests.independent.test_t72_c2_certificates import (
    combinations,
    fixture_keys,
    negative,
    vector,
    wire,
)
from tests.independent.test_t72_c2_engines import check_schedule
from tests.independent.test_t72_c2_sampling import CASES, enumerate_risk
from tests.independent.test_topology import exhaustive


def stratified():
    tables = []
    for groups, prior, minimum in CASES:
        with pytest.MonkeyPatch.context() as patch:
            result = enumerate_risk(groups, prior, minimum, patch)
        tables.append({"groups": groups, "prior": prior, "minimum": minimum, **result})
    return tables


def early():
    """Exercise a real non-proven incumbent independently of wall-clock speed."""
    original = cp_model.CpSolver.solve

    def first(solver, *args, **kwargs):
        solver.parameters.stop_after_first_solution = True
        return original(solver, *args, **kwargs)

    rng = Random(7213)
    records = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cp_model.CpSolver, "solve", first)
        for i in range(40):
            tasks = {}
            for j in range(5):
                tasks[str(j)] = {
                    "parents": [p for p in tasks if rng.random() < 0.18],
                    "options": {
                        a: {"cost": rng.randint(0, 9), "duration": rng.randint(1, 5)} for a in "ab"
                    },
                }
            deadline = 11
            budget = 32
            opt = exhaustive(tasks, deadline, budget)
            value = topology.solve(tasks, deadline, budget, use_hint=False)
            check_schedule(value, tasks, deadline, budget, opt)
            records.append(
                {
                    "index": i,
                    "status": value["solver_status"],
                    "bound": value["objective_bound"],
                    "true_optimum": None if opt is None else opt[0] * (deadline + 1) + opt[1],
                    "objective": value["objective"],
                }
            )
    assert any(r["status"] == "feasible" for r in records)
    return records


def historical():
    folder = Path("research/t65")
    pairs = [s.split() for s in (folder / "SHA256SUMS").read_text().splitlines()]
    assert len(pairs) == 10
    for digest, relative in pairs:
        assert sha256((folder / relative).read_bytes()).hexdigest() == digest
    evidence = {}
    for version in ("2025-11-25", "2026-07-28"):
        results = json.loads((folder / (version + ".json")).read_bytes())
        for row in results.values():
            assert row["passed"] == sum(c["status"] == "SUCCESS" for c in row["checks"])
            assert row["failed"] == sum(c["status"] == "FAILURE" for c in row["checks"])
        for scored in (True, False):
            group = {k: r for k, r in results.items() if r["scored"] == scored}
            evidence[version + (" scored" if scored else " unscored")] = {
                "scenarios": len(group),
                "successes": sum(v["passed"] for v in group.values()),
                "failures": sum(v["failed"] for v in group.values()),
                "failed_scenarios": sorted(k for k, v in group.items() if v["failed"]),
            }
    return evidence


def receipts():
    signer, _, kid = fixture_keys()
    envelopes = {}
    for v in range(1, 5):
        body = wire(vector(v, kid), signer)
        packed = json.dumps(body, separators=(",", ":")).encode()
        envelopes[str(v)] = sha256(packed).hexdigest()
    states = Counter(g["state"] for _, g in combinations())
    example = next(g for _, g in combinations() if g["state"] == "certified")
    return {
        "legacy_envelope_sha256": envelopes,
        "v5_states": dict(states),
        "signed_inconsistencies": len(list(negative(vector(5, kid, example)))),
    }


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "stratified": stratified(),
                "cp_sat_first": early(),
                "dsse": receipts(),
                "t65_fixture_only": historical(),
            },
            indent=2,
            sort_keys=True,
        )
    )
