"""Independent, offline review of the pinned provisional Astra V6 prototype.

No target evaluation, signature, authorization, network access or production import.
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
from fractions import Fraction
from hashlib import sha256
from math import lcm
from pathlib import Path
from random import Random
from zipfile import ZipFile

ARCHIVE = Path("E:/Downloads/AIS-ASTRA-RESEARCH-V6-PROVISOIRE.zip")
SHA256 = "a52ff04136b52e765db9e35c207ff66adeb04a5fd34d108f86df6d232fcba06f"


def load_reference():
    """Only import the reviewed module, with its exact archived byte identity."""
    raw = ARCHIVE.read_bytes()
    if sha256(raw).hexdigest() != SHA256:
        raise ValueError("unrecognized_v6_archive")
    with ZipFile(ARCHIVE) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    checks = dict(
        line.split("  ", 1)[::-1] for line in entries["MANIFEST.sha256"].decode().splitlines()
    )
    if checks.keys() != entries.keys() - {"MANIFEST.sha256"}:
        raise ValueError("incomplete_v6_manifest")
    if any(sha256(entries[name]).hexdigest() != digest for name, digest in checks.items()):
        raise ValueError("v6_hash_mismatch")
    # exec has no untrusted entry point. Its input is the reviewed, pinned 1,417-byte module.
    spec = importlib.util.spec_from_loader("ais_v6_targeted_review", loader=None)
    module = importlib.util.module_from_spec(spec)
    exec(  # noqa: S102
        compile(entries["06-audit/targeted.py"], "archived_v6_targeted.py", "exec"), module.__dict__
    )
    return module, entries


def cp_reference(strata, cap):
    """Integer CP-SAT covering constraint and three lexicographic objectives.

    This independent oracle uses the classical 0/1 optimization solver. Each
    earlier optimum is fixed before solving the next objective. No production use.
    """
    from ortools.sat.python import cp_model

    base = sum(w * (1 if u is None else u) for w, u, _, _ in strata)
    gains = [w * ((1 if u is None else u) - v) for w, u, v, _ in strata]
    scale = lcm(*(v.denominator for v in [base, cap, *gains]))
    integer = [int(g * scale) for g in gains]
    need = int((base - cap) * scale)
    model = cp_model.CpModel()
    take = [model.new_bool_var(f"select_{i}") for i in range(len(strata))]
    gain = sum(c * x for c, x in zip(integer, take, strict=True))
    spend = sum(s[3] * x for s, x in zip(strata, take, strict=True))
    model.add(gain >= need)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.max_time_in_seconds = 5
    for objective, minimize in ((spend, True), (gain, False)):
        if minimize:
            model.minimize(objective)
        else:
            model.maximize(objective)
        status = solver.solve(model)
        if status == cp_model.INFEASIBLE:
            return None
        if status != cp_model.OPTIMAL:
            raise AssertionError("oracle_not_optimal")
        model.add(objective == solver.value(objective))
    # Lexicographic tuple tie-break, same tuple contract as the supplied prototype.
    for bit in take:
        model.minimize(bit)
        if solver.solve(model) != cp_model.OPTIMAL:
            raise AssertionError("oracle_not_optimal")
        model.add(bit == solver.value(bit))
    bits = tuple(solver.value(bit) for bit in take)
    return (
        sum(s[3] for s, b in zip(strata, bits, strict=True) if b),
        base - Fraction(sum(c * b for c, b in zip(integer, bits, strict=True)), scale),
        bits,
    )


def original_cases():
    rng = Random(6316)
    for i in range(512):
        n = 2 + i % 6
        weights = [rng.randint(1, 9) for _ in range(n)]
        rows = [
            (
                Fraction(x, sum(weights)),
                rng.choice([None, Fraction(1, 20), Fraction(1, 10), Fraction(1, 4)]),
                rng.choice([Fraction(1, 20), Fraction(1, 10), Fraction(1, 5)]),
                rng.randint(1, 10),
            )
            for x in weights
        ]
        yield rows, rng.choice([Fraction(1, 10), Fraction(3, 20), Fraction(1, 5)])


def replay(module, entries):
    with tempfile.TemporaryDirectory(prefix="ais-c2-v6-") as directory:
        for name in ("targeted.py", "replay.py"):
            Path(directory, name).write_bytes(entries["06-audit/" + name])
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                (
                    "import sys,runpy;sys.path.insert(0,sys.argv[1]);"
                    "runpy.run_path(sys.argv[1]+'/replay.py',run_name='__main__')"
                ),
                directory,
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )
    output = proc.stdout.replace(b"\r\n", b"\n")
    if output != entries["06-audit/RESULTS.csv"]:
        raise AssertionError("v6_csv_mismatch")
    categories = {"free": 0, "partial": 0, "full": 0, "infeasible": 0}
    for index, (strata, cap) in enumerate(original_cases()):
        result = module.plan(strata, cap)
        if result != cp_reference(strata, cap):
            raise AssertionError(("v6_cpsat_mismatch", index, result))
        if result is None:
            categories["infeasible"] += 1
        elif result[0] == 0:
            categories["free"] += 1
        elif result[0] == sum(s[3] for s in strata):
            categories["full"] += 1
        else:
            categories["partial"] += 1
    return {
        "cases": 512,
        "exact_csv_sha256": sha256(output).hexdigest(),
        "cp_sat_disagreements": 0,
        "categories": categories,
    }


def simultaneous_counterexample(module):
    """Two individually 95%-valid bounds with disjoint failures on twenty atoms."""
    masses = [Fraction(1, 2)] * 2
    cap = Fraction(1, 2)
    accepted = []
    for observation in range(20):
        upper = [Fraction(int(i != observation)) for i in range(2)]
        # True conditional loss is 1 in every stratum. Each bound fails with probability 1/20.
        accepted.append(module.certify(masses, upper, cap))
    return {
        "pointwise_failure": "1/20",
        "nominal_coverage": "19/20",
        "simultaneous_coverage": "9/10",
        "false_acceptance": str(Fraction(sum(accepted), 20)),
        "true_target_loss": "1",
        "threshold": str(cap),
    }


def main():
    module, entries = load_reference()
    results = {
        "archive_sha256": SHA256,
        "replay": replay(module, entries),
        "pointwise_counterexample": simultaneous_counterexample(module),
    }
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
