"""Local documented arithmetic witnesses over inputs with a known mathematical result."""

import json
import math
import platform
import subprocess
from pathlib import Path
from random import Random
from time import perf_counter

from backend.engines.independence import analyze
from backend.engines.quorum import qualify

NODE = r"""
const rows=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const gcd=(a,b)=>{a=a<0n?-a:a;b=b<0n?-b:b;while(b!==0n){[a,b]=[b,a%b]}return a;};
process.stdout.write(JSON.stringify(rows.map(([a,b])=>gcd(BigInt(a),BigInt(b)).toString())));
"""
DOTNET = r"""
$rows = ConvertFrom-Json -InputObject ([Console]::In.ReadToEnd())
$result = @($rows | ForEach-Object {
    $a = [System.Numerics.BigInteger]::Parse([string]$_[0])
    $b = [System.Numerics.BigInteger]::Parse([string]$_[1])
    [System.Numerics.BigInteger]::GreatestCommonDivisor($a,$b).ToString()
})
ConvertTo-Json -InputObject $result -Compress
"""


def binary_gcd(a, b):
    a, b = abs(a), abs(b)
    if not a or not b:
        return a or b
    shift = 0
    while not (a | b) & 1:
        a >>= 1
        b >>= 1
        shift += 1
    while not a & 1:
        a >>= 1
    while b:
        while not b & 1:
            b >>= 1
        if a > b:
            a, b = b, a
        b -= a
    return a << shift


def external(command, rows):
    result = subprocess.run(
        command,
        input=json.dumps([[str(a), str(b)] for a, b in rows]),
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    return [int(x) for x in json.loads(result.stdout)]


def witnesses(rows):
    outputs = {}
    timings = {}
    methods = {
        "python_builtin": lambda: [math.gcd(a, b) for a, b in rows],
        "python_binary": lambda: [binary_gcd(a, b) for a, b in rows],
        "node_euclid": lambda: external(["node", "-e", NODE], rows),
        "dotnet_builtin": lambda: external(
            ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", DOTNET], rows
        ),
    }
    for name, method in methods.items():
        start = perf_counter()
        outputs[name] = method()
        timings[name] = perf_counter() - start
        assert len(outputs[name]) == len(rows)
    return outputs, timings


def provenance(evidence, full):
    graph = {
        "python_runtime": [],
        "node_runtime": [],
        "dotnet_runtime": [],
        "node_user_script": [],
        "python_builtin_code": [],
        "python_binary_script": [],
        "dotnet_builtin_code": [],
    }
    dependencies = {
        "python_builtin": ["python_runtime", "python_builtin_code"],
        "python_binary": ["python_runtime", "python_binary_script"],
        "node_euclid": ["node_runtime", "node_user_script"],
        "dotnet_builtin": ["dotnet_runtime", "dotnet_builtin_code"],
    }
    if full:
        graph.update({"input_fixture": [], "local_platform": [], "gcd_specification": []})
        for parents in dependencies.values():
            parents.extend(("input_fixture", "local_platform", "gcd_specification"))
    origins = {k: k for k in graph}
    return {"graph": dependencies, "origins": origins, "evidence": list(evidence)}


def main():
    rng = Random(91)
    rows = []
    truth = []
    for i in range(128):
        r = rng.getrandbits(256) + 1
        g = rng.getrandbits(128) + 1
        a, b = g * r, g * (r + 1)
        rows.append((-a if i % 2 else a, -b if i % 3 else b))
        truth.append(g)
    rows.extend([(0, 17), (-17, 0), (0, 0)])
    truth.extend([17, 17, 0])
    outputs, times = witnesses(rows)
    assert all(v == truth for v in outputs.values())
    # Actual computation on deliberately corrupted shared fixture. No program
    # or runtime is modified. All witnesses agree on the wrong original result.
    corrupted = [(2 * a, 2 * b) for a, b in rows]
    wrong, wrong_times = witnesses(corrupted)
    assert all(v == [2 * g for g in truth] for v in wrong.values())
    full = provenance(outputs, True)
    conditional = provenance(outputs, False)
    f = analyze(**full)
    c = analyze(**conditional)
    assert (f["lower"], f["upper"]) == (1, 1) and (c["lower"], c["upper"]) == (3, 3)
    q_full = qualify(**full, quorum=3, domain_failures=1, individual_failures=0)
    q_all = qualify(**conditional, quorum=3, domain_failures=1, individual_failures=0)
    selected = conditional | {"evidence": c["selected"]}
    q_selected = qualify(**selected, quorum=2, domain_failures=1, individual_failures=0)
    assert not q_full["qualified"] and not q_all["qualified"] and q_selected["qualified"]
    result = {
        "scope": "synthetic known gcd cohort, three local runtimes, declared failure domains",
        "preconditions_conditional": "fixture, gcd specification and local platform integrity assumed; declared runtime and implementation domains only; no claim of statistical independence",
        "python": platform.python_version(),
        "node": subprocess.check_output(["node", "--version"], text=True).strip(),
        "dotnet": subprocess.check_output(
            ["pwsh", "-NoProfile", "-Command", "[System.Environment]::Version.ToString()"],
            text=True,
        ).strip(),
        "cases": [
            {"a": str(a), "b": str(b), "expected": str(g)}
            for (a, b), g in zip(rows, truth, strict=True)
        ],
        "outputs": {k: list(map(str, v)) for k, v in outputs.items()},
        "seconds": times,
        "corrupted_fixture_outputs": {k: list(map(str, v)) for k, v in wrong.items()},
        "corrupted_seconds": wrong_times,
        "full_provenance": full,
        "conditional_provenance": conditional,
        "full_independence": f,
        "conditional_independence": c,
        "full_quorum": q_full,
        "all_conditional_quorum": q_all,
        "selected_conditional_quorum": q_selected,
    }
    path = Path(__file__).with_name("results") / "independence-local-t91.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(
        "known results",
        len(truth),
        "witnesses",
        len(outputs),
        "shared corruption affected",
        sum(g != 0 for g in truth),
        "full packing",
        f["lower"],
        "conditional packing",
        c["lower"],
        "selected quorum",
        q_selected["qualified"],
    )


if __name__ == "__main__":
    main()
