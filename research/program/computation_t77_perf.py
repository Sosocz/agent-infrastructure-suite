"""Compare integer CSE packets with ordinary node memoization. Emit JSON to stdout."""

import json
import zlib
from math import prod
from statistics import median
from time import perf_counter_ns

from backend.engines.computation import Computation, evaluate


def reference(spec):
    cache = dict(spec.values)
    count = 0

    def value(key):
        nonlocal count
        if key not in cache:
            node = spec.nodes[key]
            operands = [value(parent) for parent in node.parents]
            cache[key] = {"sum": sum, "product": prod, "min": min, "max": max}[node.operation](
                operands
            )
            count += 1
        return cache[key]

    outputs = {key: str(value(key)) for key in spec.outputs}
    return outputs, count


def main():
    rows = []
    for irrelevant in (0, 64, 256):
        nodes = {f"a{i}": {"operation": "sum", "parents": ["x", "y"]} for i in range(16)}
        nodes["answer"] = {"operation": "sum", "parents": list(nodes)}
        nodes.update(
            {
                f"unused{i}": {"operation": "product", "parents": ["x", "y"]}
                for i in range(irrelevant)
            }
        )
        spec = Computation.model_validate(
            {"values": {"x": 3, "y": 5}, "nodes": nodes, "outputs": ["answer"]}
        )
        candidate = evaluate(spec)
        expected, calls = reference(spec)
        assert candidate["outputs"] == expected
        packet_spec = Computation.model_validate(candidate["packet"])
        assert evaluate(packet_spec)["outputs"] == expected
        samples = [[], []]
        methods = (evaluate, reference)
        for repetition in range(13):
            for index in (0, 1) if repetition % 2 == 0 else (1, 0):
                start = perf_counter_ns()
                methods[index](spec)
                elapsed = (perf_counter_ns() - start) / 1e6
                if repetition >= 2:
                    samples[index].append(elapsed)
        full = json.dumps(spec.model_dump(), separators=(",", ":")).encode()
        packet = json.dumps(candidate["packet"], separators=(",", ":")).encode()
        rows.append(
            {
                "irrelevant_nodes": irrelevant,
                "outputs_equal": True,
                "candidate_arithmetic_nodes": candidate["operations_evaluated"],
                "reference_arithmetic_nodes": calls,
                "candidate_median_ms": median(samples[0]),
                "reference_median_ms": median(samples[1]),
                "candidate_samples_ms": samples[0],
                "reference_samples_ms": samples[1],
                "full_json_bytes": len(full),
                "packet_json_bytes": len(packet),
                "full_zlib_bytes": len(zlib.compress(full, 9)),
                "packet_zlib_bytes": len(zlib.compress(packet, 9)),
            }
        )
    print(
        json.dumps(
            {
                "protocol": "two warmups then eleven alternating paired measurements, validated input",
                "cases": rows,
                "limits": [
                    "Three fixed small-integer DAGs with the same requested output.",
                    "Reference uses ordinary memoization by node identity and only returns outputs.",
                    "Candidate also hashes expressions and constructs a packet. Timings expose that overhead.",
                    "Both compressed sizes use zlib level 9 on compact JSON. Other tasks may need omitted nodes.",
                    "No HTTP, database, network, token or monetary costs measured.",
                ],
            }
        )
    )


if __name__ == "__main__":
    main()
