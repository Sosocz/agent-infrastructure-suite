"""Quorum resilience under declared common-cause and individual failures.

For a fixed witness set, affected witnesses may lie or remain silent. All others
must be correct, available and agree on the same proposition and revision.
This calculation establishes neither provenance completeness nor network delivery.
"""

from itertools import combinations, islice
from math import comb

from backend.engines.independence import _expand


def qualify(graph, origins, evidence, quorum, domain_failures, individual_failures, limit=65536):
    records = _expand(graph, origins, evidence)
    n = len(records)
    if any(
        type(x) is not int or not low <= x <= high
        for x, low, high in (
            (quorum, 1, n),
            (domain_failures, 0, 4096),
            (individual_failures, 0, n),
            (limit, 1, 65536),
        )
    ):
        raise ValueError("invalid_quorum_limits")
    unknown = sorted(k for k, (_, missing) in records.items() if missing)
    base = {
        "scope": "declared_common_cause_model",
        "population": n,
        "quorum": quorum,
        "domain_failures": domain_failures,
        "individual_failures": individual_failures,
        "assumptions": [
            "same_proposition_revision_and_validity_scope",
            "distinct_witness_identities",
            "complete_declared_failure_domains",
            "unaffected_witnesses_correct_available_and_agree",
        ],
        "unknown": unknown,
        "can_execute": False,
    }
    if unknown:
        return base | {
            "status": "incomplete_provenance",
            "anti_capture": None,
            "available": None,
            "qualified": None,
        }
    masks = {}
    for i, (roots, _) in enumerate(records.values()):
        for root in roots:
            masks[root] = masks.get(root, 0) | (1 << i)
    # Equivalent domains affect the same witnesses. Repeating one cannot enlarge
    # a union under an at-most-t failure budget. Retain a name for each witness.
    unique = {}
    for root in sorted(masks):
        unique.setdefault(masks[root], root)
    masks = {root: mask for mask, root in unique.items()}
    roots = list(masks)
    count = min(domain_failures, len(roots))
    total = comb(len(roots), count)
    # A union cannot exceed the sum of its largest constituent cardinalities.
    upper = min(n, sum(sorted((m.bit_count() for m in masks.values()), reverse=True)[:count]))
    lower, witness, examined = 0, (), 0
    for group in islice(combinations(roots, count), limit):
        union = 0
        for root in group:
            union |= masks[root]
        size = union.bit_count()
        examined += 1
        if size > lower:
            lower, witness = size, group
        if lower == upper:
            break
    if examined == total:
        upper = lower
    lower = min(n, lower + individual_failures)
    upper = min(n, upper + individual_failures)

    def below(threshold):
        if upper < threshold:
            return True
        return False if lower >= threshold else None

    safe = below(quorum)
    available = below(n - quorum + 1)
    qualified = (
        False
        if safe is False or available is False
        else (True if safe is True and available is True else None)
    )
    return base | {
        "status": "exact" if lower == upper else "bounded",
        "affected_min": lower,
        "affected_max": upper,
        "domain_witness": list(witness),
        "scenarios_examined": examined,
        "anti_capture": safe,
        "available": available,
        "qualified": qualified,
    }
