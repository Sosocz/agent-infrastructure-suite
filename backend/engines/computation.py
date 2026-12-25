"""Exact integer DAG evaluation with within-request common subexpression reuse."""

import json
from functools import reduce
from hashlib import sha256
from operator import and_, eq, floordiv, lt, mod, or_, sub, xor
from typing import Annotated, Literal

from pydantic import Field, model_validator

from backend.engines.transfers import order
from backend.schemas import Id, Input

Integer = Annotated[int, Field(strict=True, ge=-(10**9), le=10**9)]


# The order of the parents matters for these: it enters the digest as given, never sorted.
# quotient and remainder follow floor division, so a == quotient * b + remainder. equal and less give 1 or 0.
BINARY = {"difference": sub, "quotient": floordiv, "remainder": mod, "equal": eq, "less": lt}
ORDERED = {**dict.fromkeys(BINARY, 2), "select": 3}


class CalculationNode(Input):
    operation: Literal[
        "sum",
        "product",
        "min",
        "max",
        "bit_and",
        "bit_or",
        "bit_xor",
        "difference",
        "quotient",
        "remainder",
        "equal",
        "less",
        "select",
    ]
    parents: list[Id] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def arity(self):
        if len(self.parents) != ORDERED.get(self.operation, len(self.parents)):
            raise ValueError("wrong_number_of_parents")
        return self


def arrange(operation, operands):
    """One spelling per expression: operands are sorted only where their order changes nothing."""
    return list(operands) if operation in ORDERED else sorted(operands)


class Computation(Input):
    values: dict[Id, Integer] = Field(min_length=1, max_length=512)
    nodes: dict[Id, CalculationNode] = Field(max_length=512)
    outputs: list[Id] = Field(min_length=1, max_length=128)
    max_result_bits: Annotated[int, Field(strict=True, ge=1, le=4096)] = 4096

    def graph(self):
        return {key: [] for key in sorted(self.values)} | {
            key: self.nodes[key].parents for key in sorted(self.nodes)
        }

    @model_validator(mode="after")
    def valid_graph(self):
        if self.values.keys() & self.nodes.keys():
            raise ValueError("ambiguous_node")
        names = self.values.keys() | self.nodes.keys()
        if len(set(self.outputs)) != len(self.outputs) or not set(self.outputs) <= names:
            raise ValueError("invalid_outputs")
        if sum(len(n.parents) for n in self.nodes.values()) > 8192:
            raise ValueError("too_many_dependencies")
        if any(not set(n.parents) <= names for n in self.nodes.values()):
            raise ValueError("unknown_parent")
        order(self.graph())
        return self


def fingerprint(value):
    return sha256(
        json.dumps(["ais_integer_dag_v1", value], separators=(",", ":")).encode()
    ).hexdigest()


def _apply(operation, operands, bit_limit):
    if operation == "select":  # both branches are evaluated: an error in either one is an error
        return operands[1] if operands[0] else operands[2]
    if operation in BINARY:
        if operation in ("quotient", "remainder") and operands[1] == 0:
            raise ValueError("division_by_zero")
        return int(BINARY[operation](*operands))
    if operation == "product":
        if 0 in operands:
            return 0
        value = 1
        for operand in operands:
            value *= operand
            if value.bit_length() > bit_limit:
                raise ValueError("result_bit_limit")
        return value
    if operation.startswith("bit_"):
        if min(operands) < 0:
            raise ValueError("negative_bitset")
        operator = {"bit_and": and_, "bit_or": or_, "bit_xor": xor}[operation]
        return reduce(operator, operands)
    return {"sum": sum, "min": min, "max": max}[operation](operands)


def _evaluate_source(spec: Computation):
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
            key = fingerprint(
                [node.operation, arrange(node.operation, (hashes[p] for p in node.parents))]
            )
            if key in cache:
                value = cache[key]
                reused += 1
            else:
                operands = [values[p] for p in node.parents]
                value = _apply(node.operation, operands, spec.max_result_bits)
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


def _evaluate_compact(spec: Computation):
    graph = spec.graph()
    needed = set(spec.outputs)
    pending = list(needed)
    while pending:
        for parent in graph[pending.pop()]:
            if parent not in needed:
                needed.add(parent)
                pending.append(parent)
    identities, cache, records = {}, {}, []
    operations = reused = 0
    # Validation has already checked the complete graph. Evaluate only the
    # ancestor closure of the requested outputs.
    for name in order({n: graph[n] for n in sorted(needed)}):
        if name in spec.values:
            value = spec.values[name]
            structure = ("integer", value)
            if structure not in cache:
                cache[structure] = len(records)
                records.append((structure, value, fingerprint(["integer", value])))
        else:
            node = spec.nodes[name]
            parents = tuple(arrange(node.operation, (identities[p] for p in node.parents)))
            structure = (node.operation, parents)
            if structure in cache:
                reused += 1
            else:
                operands = [records[p][1] for p in parents]
                value = _apply(node.operation, operands, spec.max_result_bits)
                digest = fingerprint(
                    [node.operation, arrange(node.operation, (records[p][2] for p in parents))]
                )
                cache[structure] = len(records)
                records.append((structure, value, digest))
                operations += 1
        idx = cache[structure]
        if records[idx][1].bit_length() > spec.max_result_bits:
            raise ValueError("result_bit_limit")
        identities[name] = idx
    packet = {
        "values": {k: spec.values[k] for k in sorted(needed & spec.values.keys())},
        "nodes": {k: spec.nodes[k].model_dump() for k in sorted(needed & spec.nodes.keys())},
        "outputs": spec.outputs,
        "max_result_bits": spec.max_result_bits,
    }
    result = {
        "model": "ais_integer_dag_compact_v1",
        "scope": "caller_supplied_integer_dag",
        "can_execute": False,
        "outputs": {k: str(records[identities[k]][1]) for k in spec.outputs},
        "expression_sha256": {k: records[identities[k]][2] for k in spec.outputs},
        "operations_evaluated": operations,
        "operations_reused": reused,
        "retained_nodes": len(needed),
        "provided_nodes": len(graph),
        "packet": packet,
        "packet_bytes": len(json.dumps(packet, separators=(",", ":")).encode()),
        "input_bytes": len(json.dumps(spec.model_dump(), separators=(",", ":")).encode()),
    }
    aliases = {k: f"e{identities[k]}" for k in spec.outputs}
    compact_packet = {
        "values": {},
        "nodes": {},
        "outputs": list(dict.fromkeys(aliases.values())),
        "max_result_bits": spec.max_result_bits,
    }
    for i, (structure, value, _) in enumerate(records):
        op, operands = structure
        name = f"e{i}"
        if op == "integer":
            compact_packet["values"][name] = value
        else:
            compact_packet["nodes"][name] = {
                "operation": op,
                "parents": [f"e{p}" for p in operands],
            }
    packet_bytes = len(json.dumps(compact_packet, separators=(",", ":")).encode())
    transport = {"packet": compact_packet, "output_aliases": aliases}
    result.update(
        transport
        | {
            "packet_bytes": packet_bytes,
            "source_packet_bytes": result["packet_bytes"],
            "transport_bytes": len(json.dumps(transport, separators=(",", ":")).encode()),
            "unique_nodes": len(records),
        }
    )
    return result


def evaluate(spec: Computation, *, compact=False):
    return _evaluate_compact(spec) if compact else _evaluate_source(spec)
