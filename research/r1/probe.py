"""Exercise the installed engines directly, without running any archive code."""

import json
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from backend.engines import coverage, economics, experiments, transfers


def probe():
    item = {"item": "x", "status": "success", "format": "json", "sha256": "a" * 64}
    alt = item | {"format": "csv", "sha256": "b" * 64}
    charge = {
        "charge_id": "a",
        "amount_micros": 100,
        "basis": "billed",
        "outcome": "success",
        "category": "model",
        "model": "m",
        "attempt": "t",
    }
    a, b, r = 2**53, 2**53 + 2, 2.2204460492503126e-16
    return {
        "coverage_two_digests": coverage.coverage(
            {"x": 1}, [("observer", [item, alt])], critical=[]
        ),
        "one_charge_settled": economics.costs([charge]),
        "transfer_id_only": transfers.plan({"a": [], "b": ["a"], "c": ["b"]}, ["a", "b"]),
        "vault_current_accepts": experiments.compare([a], [b], rel_tol=r)["within_tolerance"],
        "vault_exact_accepts": abs(a - b) <= Fraction(r) * b,
    }


if __name__ == "__main__":
    root = Path(__file__).parent
    original = json.loads((root / "reference/ais_rd_results.json").read_text())[
        "snapshot_observations"
    ]
    observed = probe()
    print(
        json.dumps(
            {
                "observed": observed,
                "same_as_reference": {k: v == original[k] for k, v in observed.items()},
                "version_change": transfers.revalidate(
                    {"a": [], "b": ["a"], "c": ["b"]},
                    ["a", "b"],
                    {"a": "1", "b": "1"},
                    {"a": "2", "b": "1"},
                    ["a", "b"],
                ),
                "source_sha256": {
                    m.__name__: sha256(Path(m.__file__).read_bytes()).hexdigest()
                    for m in (coverage, economics, experiments, transfers)
                },
            },
            indent=2,
        )
    )
