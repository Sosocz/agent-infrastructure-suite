"""Frozen T77 computation comparator and compact packet metrics."""

import json
import zlib
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from backend.engines.computation import Computation, evaluate, fingerprint
from backend.engines.transfers import order
from research.program.computation_t77_perf import reference


def legacy_evaluate(spec: Computation):
    graph = spec.graph()
    needed = set(spec.outputs)
    pending = list(needed)
    while pending:
        for parent in graph[pending.pop()]:
            if parent not in needed:
                needed.add(parent)
                pending.append(parent)
    values, hashes, cache = {}, {}, {}
    operations = reused = 0
    for name in order(graph):
        if name not in needed:
            continue
        if name in spec.values:
            value = spec.values[name]
            key = fingerprint(["integer", value])
        else:
            node = spec.nodes[name]
            key = fingerprint([node.operation, sorted(hashes[p] for p in node.parents)])
            if key in cache:
                value = cache[key]
                reused += 1
            else:
                operands = [values[p] for p in node.parents]
                if node.operation == "product":
                    # Check progressively to keep intermediate products bounded.
                    value = 0 if 0 in operands else 1
                    if value:
                        for operand in operands:
                            value *= operand
                            if value.bit_length() > spec.max_result_bits:
                                raise ValueError("result_bit_limit")
                else:
                    value = {"sum": sum, "min": min, "max": max}[node.operation](operands)
                operations += 1
        if value.bit_length() > spec.max_result_bits:
            raise ValueError("result_bit_limit")
        values[name], hashes[name], cache[key] = value, key, value
    packet = {
        "values": {k: spec.values[k] for k in sorted(needed & spec.values.keys())},
        "nodes": {k: spec.nodes[k].model_dump() for k in sorted(needed & spec.nodes.keys())},
        "outputs": spec.outputs,
        "max_result_bits": spec.max_result_bits,
    }
    return {
        "model": "ais_integer_dag_v1",
        "scope": "caller_supplied_integer_dag",
        "can_execute": False,
        "outputs": {k: str(values[k]) for k in spec.outputs},
        "expression_sha256": {k: hashes[k] for k in spec.outputs},
        "operations_evaluated": operations,
        "operations_reused": reused,
        "retained_nodes": len(needed),
        "provided_nodes": len(graph),
        "packet": packet,
        "packet_bytes": len(json.dumps(packet, separators=(",", ":")).encode()),
        "input_bytes": len(json.dumps(spec.model_dump(), separators=(",", ":")).encode()),
    }


def workload(groups, irrelevant):
    nodes = {}
    names = []
    for i in range(groups):
        copies = [f"a{i}_{j}" for j in range(16)]
        nodes.update({name: {"operation": "sum", "parents": ["x", "y"]} for name in copies})
        group = f"g{i}"
        nodes[group] = {"operation": "sum", "parents": copies}
        names.append(group)
    nodes["answer"] = {"operation": "sum", "parents": names}
    nodes.update(
        {f"unused{i}": {"operation": "product", "parents": ["x", "y"]} for i in range(irrelevant)}
    )
    return Computation(values={"x": 3, "y": 5}, nodes=nodes, outputs=["answer", *names[:8]])


def main():
    cases = []
    specs = [workload(1, 0), workload(8, 64), workload(24, 64)]
    chain = {
        f"n{i}": {"operation": "sum", "parents": ["x" if i == 0 else f"n{i - 1}", "one"]}
        for i in range(256)
    }
    specs.append(Computation(values={"x": 2, "one": 1}, nodes=chain, outputs=["n255"]))
    for spec in specs:
        expected = legacy_evaluate(spec)
        source = evaluate(spec)
        compact = evaluate(spec, compact=True)
        assert source == expected
        replay = evaluate(Computation.model_validate(compact["packet"]))
        for a, b in compact["output_aliases"].items():
            assert replay["outputs"][b] == expected["outputs"][a]
            assert replay["expression_sha256"][b] == expected["expression_sha256"][a]
        methods = [
            ("legacy", legacy_evaluate),
            ("source", evaluate),
            ("compact", lambda s: evaluate(s, compact=True)),
            ("ordinary", reference),
        ]
        times = {name: [] for name, _ in methods}
        for i in range(13):
            for name, fn in methods if i % 2 == 0 else list(reversed(methods)):
                t = perf_counter_ns()
                fn(spec)
                ms = (perf_counter_ns() - t) / 1e6
                if i >= 2:
                    times[name].append(ms)
        full = json.dumps(expected["packet"], separators=(",", ":")).encode()
        transport = json.dumps(
            {"packet": compact["packet"], "output_aliases": compact["output_aliases"]},
            separators=(",", ":"),
        ).encode()
        assert len(transport) == compact["transport_bytes"]
        row = {
            "provided_nodes": source["provided_nodes"],
            "retained_nodes": source["retained_nodes"],
            "unique_nodes": compact["unique_nodes"],
            "source_packet_bytes": len(full),
            "compact_transport_bytes": len(transport),
            "source_zlib_bytes": len(zlib.compress(full, 9)),
            "compact_zlib_bytes": len(zlib.compress(transport, 9)),
            "ms": times,
            "median_ms": {name: median(samples) for name, samples in times.items()},
        }
        cases.append(row)
        print(
            row["provided_nodes"], row["unique_nodes"], len(full), len(transport), row["median_ms"]
        )
    output = Path(__file__).with_name("results") / "computation-t88.json"
    output.write_text(
        json.dumps(
            {
                "scope": "four synthetic validated integer DAGs; compact sizes include alias map; ordinary memoization returns outputs only",
                "warmup_pairs": 2,
                "timed_pairs": 11,
                "cases": cases,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
