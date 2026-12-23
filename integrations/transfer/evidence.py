"""Local Transfer evidence selection. Only trusted application code owns a Packet.

Only citations (ID -> artifact SHA-256) and the goal name come from a model.
Always provide a fresh Capture and the caller's current authorization at check time.
"""

import base64
import json
from dataclasses import dataclass
from graphlib import TopologicalSorter
from hashlib import sha256
from math import ceil

from integrations.transfer.capture import fingerprint


def policy_digest(goals, mandatory):
    """Fingerprint the current trusted goal catalogue and its required rules."""
    return fingerprint([goals, sorted(mandatory)])


def select(costs, weights, alternatives, mandatory, budget):
    """Integer byte costs, alternatives already closed over dependencies and checked."""
    mandatory = tuple(mandatory)
    if type(budget) is not int or not 0 <= budget <= 16 * 1024**2:
        raise ValueError("invalid byte budget")
    if len(costs) > 512 or len(weights) > 128 or weights.keys() != alternatives.keys():
        raise ValueError("invalid catalogue")
    if any(type(w) is not int or not 1 <= w <= 100000 for w in weights.values()):
        raise ValueError("invalid goal weights")
    if any(type(c) is not int or not 0 <= c <= 2**31 for c in costs.values()):
        raise ValueError("invalid costs")
    if sum(map(len, alternatives.values())) > 1024 or any(
        not a or not set(a) <= costs.keys() for aa in alternatives.values() for a in aa
    ):
        raise ValueError("invalid alternatives")
    chosen = set(mandatory)
    if not chosen <= costs.keys() or sum(costs[k] for k in chosen) > budget:
        return {
            "status": "infeasible",
            "selected": [],
            "covered": [],
            "bytes": 0,
            "weight": 0,
            "weight_upper": None,
        }

    def covered(items):
        return sorted(g for g, aa in alternatives.items() if any(set(a) <= items for a in aa))

    # Baseline buys a complete justification at each step, paying for shared items once.
    used = sum(costs[k] for k in chosen)
    while True:
        candidates = []
        shared = {}
        for goal in set(weights) - set(covered(chosen)):
            for a in alternatives[goal]:
                extra = frozenset(a) - chosen
                shared.setdefault(extra, set()).add(goal)
        for extra, goals in shared.items():
            price = sum(costs[k] for k in extra)
            if price + used <= budget:
                benefit = sum(weights[g] for g in goals)
                candidates.append((-(benefit / max(1, price)), price, sorted(extra)))
        if not candidates:
            break
        _, price, extra = min(candidates)
        chosen.update(extra)
        used += price
    status = "feasible_greedy"
    upper = sum(weights[g] for g, a in alternatives.items() if a)
    try:
        from ortools.sat.python import cp_model
    except ImportError:
        cp_model = None
    if cp_model is not None:
        m = cp_model.CpModel()
        x = {k: m.new_bool_var(k) for k in costs}
        for k in mandatory:
            m.add(x[k] == 1)
        cost = sum(costs[k] * v for k, v in x.items())
        m.add(cost <= budget)
        value = 0
        for g, aa in alternatives.items():
            justified = []
            for a in aa:
                y = m.new_bool_var("alternative")
                for k in a:
                    m.add(y <= x[k])
                justified.append(y)
            z = m.new_bool_var(g)
            m.add(z <= sum(justified))
            value += weights[g] * z
        m.maximize((budget + 1) * value - cost)
        for k, v in x.items():
            m.add_hint(v, int(k in chosen))
        solver = cp_model.CpSolver()
        solver.parameters.num_workers = 1
        solver.parameters.max_time_in_seconds = 1
        code = solver.solve(m)
        if code in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            solution = {k for k, v in x.items() if solver.value(v)}

            def score(items):
                return sum(weights[g] for g in covered(items)), -sum(costs[k] for k in items)

            chosen = max((solution, chosen), key=score)
            status = solver.status_name(code).lower()
            upper = min(upper, ceil((solver.best_objective_bound + budget) / (budget + 1)))
        elif code != cp_model.UNKNOWN:
            raise RuntimeError("solver rejected feasible catalogue")
    goals = covered(chosen)
    cost = sum(costs[k] for k in chosen)
    weight = sum(weights[g] for g in goals)
    if cost > budget or not set(mandatory) <= chosen:
        raise RuntimeError("invalid selection witness")
    return {
        "selected": sorted(chosen),
        "covered": goals,
        "bytes": cost,
        "weight": weight,
        "weight_upper": weight if status == "optimal" else upper,
        "status": status,
    }


@dataclass
class Packet:
    transfer: str
    revision: str
    policy_digest: str
    scope_id: str
    lines: bytes
    hashes: dict
    alternatives: dict
    mandatory: frozenset
    selection: dict

    def consume(self, client, snapshot, resolve_access, *, current_policy_digest):
        """Return verified immutable evidence for the current trusted consumer.

        resolve_access maps authorized task IDs to independently observed parents.
        Omit unresolved contradictions, incomplete provenance and external actions.
        """
        from copy import deepcopy

        if current_policy_digest != self.policy_digest or not self.hashes:
            raise ValueError("unknown evidence scope")
        current = deepcopy(snapshot)
        selected = frozenset(self.hashes)
        if not self.mandatory <= selected:
            raise ValueError("incomplete evidence")
        receipt = client.transfers.get(self.transfer)
        if receipt["manifest_sha256"] != self.revision:
            raise ValueError("changed revision")
        contents = {key: bytes(current.contents[key]) for key in selected}
        if any(sha256(data).hexdigest() != self.hashes[key] for key, data in contents.items()):
            raise ValueError("changed evidence")

        def check_access():
            observed = resolve_access()
            for key in selected:
                parents = observed.get(key)
                if parents is None:
                    raise ValueError("evidence unavailable")
                if not isinstance(parents, (list, tuple, set, frozenset)):
                    raise TypeError("expected observed parent identifiers")
                if set(parents) != set(receipt["manifest"]["dependencies"][key]):
                    raise ValueError("inconsistent evidence dependencies")
                if not selected.issuperset(parents):
                    raise ValueError("incomplete evidence")

        check_access()
        eligible = current.revalidate(client, self.transfer, selected)["reusable"]
        check_access()
        if not selected <= set(eligible):
            raise ValueError("evidence unavailable")
        return contents

    def check(
        self, client, current, authorized, goal, citations, *, response_scope, current_policy_digest
    ):
        """Check evidence coverage only. No action, certificate or reuse grant is issued."""
        if (
            response_scope != self.scope_id
            or current_policy_digest != self.policy_digest
            or not isinstance(goal, str)
            or goal not in self.alternatives
            or not isinstance(citations, dict)
            or not citations
        ):
            return "unknown"
        if any(k not in self.hashes or self.hashes[k] != v for k, v in citations.items()):
            return "unknown"
        receipt = client.transfers.get(self.transfer)
        if receipt["manifest_sha256"] != self.revision or any(
            current.manifest[k] != receipt["manifest"].get(k, [])
            for k in ("goal", "constraints", "dependencies")
        ):
            return "unknown"
        eligible = set(current.revalidate(client, self.transfer, authorized)["reusable"])
        if not self.mandatory <= eligible or not citations.keys() <= eligible:
            return "unknown"
        return (
            "documented"
            if any(a <= citations.keys() for a in self.alternatives[goal])
            else "unknown"
        )


def prepare(client, transfer, revision, current, authorized, goals, mandatory, budget):
    """Build from an immutable authorized snapshot and an externally trusted catalogue.

    goals maps a name to {weight, alternatives}, where each alternative lists task IDs.
    Mandatory rules and their ancestors consume the same payload budget.
    """
    receipt = client.transfers.get(transfer)
    if receipt["manifest_sha256"] != revision:
        raise ValueError("untrusted manifest revision")
    graph = receipt["manifest"]["dependencies"]
    if (
        len(graph) > 512
        or len(goals) > 128
        or sum(len(spec["alternatives"]) for spec in goals.values()) > 1024
    ):
        raise ValueError("catalogue too large")
    eligible = set(current.revalidate(client, transfer, authorized)["reusable"])
    closure = {}
    for k in TopologicalSorter(graph).static_order():
        closure[k] = {k}.union(*(closure[p] for p in graph[k]))

    def expand(ids):
        if not isinstance(ids, (list, tuple)) or not all(
            isinstance(k, str) and k in graph for k in ids
        ):
            raise ValueError("invalid evidence IDs")
        return frozenset().union(*(closure[k] for k in ids))

    required = expand(mandatory)
    weights = {g: s["weight"] for g, s in goals.items()}
    alternatives = {}
    for g, spec in goals.items():
        expanded = [expand(ids) for ids in spec["alternatives"]]
        if any(not a for a in expanded):
            raise ValueError("empty justification")
        alternatives[g] = [a for a in expanded if a <= eligible]
    needed = required.union(*(a for aa in alternatives.values() for a in aa))
    lines, hashes = {}, {}
    for k in sorted(needed & eligible):
        data = current.contents[k]
        digest = sha256(data).hexdigest()
        if digest != receipt["manifest"]["artifacts"][k]:
            raise ValueError("artifact changed during selection")
        try:
            content = {"text": data.decode("utf-8")}
        except UnicodeDecodeError:
            content = {"base64": base64.b64encode(data).decode("ascii")}
        lines[k] = (
            json.dumps(
                {"id": k, "sha256": digest, **content}, ensure_ascii=False, separators=(",", ":")
            )
            + "\n"
        ).encode()
        hashes[k] = digest
    result = select({k: len(v) for k, v in lines.items()}, weights, alternatives, required, budget)
    selected = result["selected"]
    policy = policy_digest(goals, mandatory)
    scope = fingerprint([transfer, revision, policy, [(k, hashes[k]) for k in selected]])
    return Packet(
        transfer,
        revision,
        policy,
        scope,
        b"".join(lines[k] for k in selected),
        {k: hashes[k] for k in selected},
        alternatives,
        required,
        result,
    )
