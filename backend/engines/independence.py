"""Declared provenance only. An upstream failure demands review, not an automatic verdict."""

from collections import defaultdict
from graphlib import TopologicalSorter
from heapq import heapify, heappop, heappush
from itertools import combinations


def _identifier(name):
    return (
        type(name) is str and 0 < len(name) <= 128 and name.isprintable() and name == name.strip()
    )


def _expand(graph, origins, evidence):
    if type(graph) is not dict or type(origins) is not dict or type(evidence) is not list:
        raise ValueError("invalid_graph")
    if len(graph) + len(origins) > 4096 or not 1 <= len(evidence) <= 512:
        raise ValueError("graph_limit")
    if graph.keys() & origins.keys():
        raise ValueError("ambiguous_origin")
    if not all(map(_identifier, [*graph, *origins, *origins.values(), *evidence])):
        raise ValueError("invalid_identifier")
    if len(set(evidence)) != len(evidence):
        raise ValueError("duplicate_evidence")
    if any(type(v) is not list for v in graph.values()) or sum(map(len, graph.values())) > 16384:
        raise ValueError("invalid_edges")
    if not all(_identifier(p) for parents in graph.values() for p in parents):
        raise ValueError("invalid_parent")
    labels = sorted(set(origins.values()))
    bits = {v: 1 << i for i, v in enumerate(labels)}
    records = {node: (bits[source], False) for node, source in origins.items()}
    for node in TopologicalSorter(graph).static_order():
        if node in records:
            continue
        parents = graph.get(node, [])
        mask, unknown = 0, not parents
        for parent in parents:
            inherited, missing = records[parent]
            mask |= inherited
            unknown |= missing
        records[node] = (mask, unknown)
    expanded = {}
    cells = 0
    for node in evidence:
        mask, unknown = records.get(node, (0, True))
        cells += mask.bit_count()
        if cells > 16384:
            raise ValueError("expanded_graph_limit")
        registered = set()
        while mask:
            low = mask & -mask
            registered.add(labels[low.bit_length() - 1])
            mask ^= low
        expanded[node] = (frozenset(registered), unknown)
    return expanded


def trace(graph, origins, evidence):
    return {
        key: None if unknown else roots
        for key, (roots, unknown) in _expand(graph, origins, evidence).items()
    }


def _cover(known):
    """Lazy greedy set cover. Stale scores are upper bounds since pending only shrinks."""
    masks = defaultdict(int)
    for i, roots in enumerate(known.values()):
        for root in roots:
            masks[root] |= 1 << i
    heap = [(-mask.bit_count(), label) for label, mask in masks.items()]
    heapify(heap)
    pending = (1 << len(known)) - 1
    hits = []
    while pending:
        old, label = heappop(heap)
        mask = masks[label] & pending
        score = -mask.bit_count()
        if score == old:
            pending ^= mask
            hits.append(label)
        elif mask:
            heappush(heap, (score, label))
    return hits


def _pack_masks(known, order, roots):
    """Keep the longest feasible witness for each used mask. Identical sets conflict."""
    bits = {label: 1 << i for i, label in enumerate(sorted(roots))}
    unique = {}
    for key in order:
        unique.setdefault(sum(bits[label] for label in known[key]), key)
    states = {0: ()}
    for mask, item in unique.items():
        for used, witness in list(states.items()):
            if mask & used:
                continue
            union = mask | used
            if len(states.get(union, ())) <= len(witness):
                states[union] = (*witness, item)
    return max(states.values(), key=len)


def _components(known, order):
    """Connected components of the evidence/origin incidence graph, without pairwise edges."""
    by_origin = defaultdict(list)
    for item in order:
        for root in known[item]:
            by_origin[root].append(item)
    remaining = set(order)
    expanded = set()
    components = []
    for start in order:
        if start not in remaining:
            continue
        remaining.remove(start)
        stack = [start]
        component = {}
        while stack:
            item = stack.pop()
            component[item] = known[item]
            for root in known[item] - expanded:
                expanded.add(root)
                for other in by_origin[root]:
                    if other in remaining:
                        remaining.remove(other)
                        stack.append(other)
        components.append(component)
    return components


def disjoint(evidence, limit=65536):
    """Small-instance oracle. Limit exhaustive search and always retain a feasible witness."""
    if type(limit) is not int or not 1 <= limit <= 65536:
        raise ValueError("invalid_limit")
    known = {k: v for k, v in evidence.items() if v is not None}
    if any(not isinstance(v, (set, frozenset)) or not v for v in known.values()):
        raise ValueError("invalid_origins")
    order = sorted(known, key=lambda x: (len(known[x]), x))
    selected = []
    used = set()
    for item in order:
        if used.isdisjoint(known[item]):
            used.update(known[item])
            selected.append(item)
    # Any packing uses at least the minimum set size per selected item.
    roots = set().union(*known.values())
    cardinality = min(len(order), len(roots) // len(known[order[0]])) if order else 0
    hits = _cover(known)
    upper = min(cardinality, len(hits))
    method = "bounds"
    if len(order) <= 16 and upper > len(selected):
        method = "enumeration"
        while upper > len(selected) and limit:
            for group in combinations(order, upper):
                if not limit:
                    break
                limit -= 1
                sets = [known[k] for k in group]
                if sum(map(len, sets)) == len(set().union(*sets)):
                    selected = list(group)
                    break
            else:
                upper -= 1
    elif upper > len(selected) and len(roots) <= 12 and len(order) * (1 << len(roots)) <= limit:
        selected = _pack_masks(known, order, roots)
        upper = len(selected)
        method = "mask_dp"
    elif upper > len(selected) and limit > 1:
        components = _components(known, order)
        if 1 < len(components) <= limit:
            # Components have disjoint origin sets, so their feasible witnesses and
            # upper bounds add. Share the existing search budget across components.
            reports = [disjoint(component, limit // len(components)) for component in components]
            selected = [item for report in reports for item in report["selected"]]
            upper = min(upper, sum(report["upper"] for report in reports))
            method = "components"
    return {
        "hitting_set": hits,
        "cardinality_bound": cardinality,
        "method": method,
        "selected": sorted(selected),
        "lower": len(selected),
        "upper": upper,
        "optimal": upper == len(selected),
        "unknown": sorted(evidence.keys() - known.keys()),
        "scope": "disjoint_on_recorded_origins",
    }


def analyze(graph, origins, evidence, failed=None):
    """Report shared causes and a feasible set among complete, unaffected evidence."""
    records = _expand(graph, origins, evidence)
    failed = [] if failed is None else failed
    if (
        type(failed) is not list
        or not all(map(_identifier, failed))
        or not set(failed) <= set(origins.values())
    ):
        raise ValueError("unknown_cause")
    excluded = set(failed)
    inverse = defaultdict(list)
    affected = []
    unknown = []
    eligible = {}
    for item, (roots, incomplete) in sorted(records.items()):
        for source in roots:
            inverse[source].append(item)
        if incomplete:
            unknown.append(item)
        if roots & excluded:
            affected.append(item)
        elif not incomplete:
            eligible[item] = roots
    shared = {source: ids for source, ids in sorted(inverse.items()) if len(ids) > 1}
    return disjoint(eligible) | {"unknown": unknown, "shared": shared, "affected": affected}
