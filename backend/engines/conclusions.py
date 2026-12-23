"""Verdicts for a web of revisable conclusions, and a full recomputation used as reference.

A claim is a question. Each branch is one author's answer to it, with a statement digest and
the premises that support it. Branches compete: two supported branches with different
statements make the claim `contested`, which dependents treat as unresolved. Premises pin what
their author actually read (a fact version, a statement digest). A pinned premise that moved is
unresolved, not refuted, until its author revises.

Truth-maintenance lineage: Doyle 1979 (justifications), de Kleer 1986 (competing contexts).
Stopping at unchanged values is the early cutoff of incremental build systems (Mokhov, Mitchell
and Peyton Jones 2018). Verdicts follow declared dependencies only and never authorize an action.
"""

from collections import deque
from heapq import heapify, heappop, heappush
from typing import Annotated, Literal

from pydantic import Field, model_validator

from backend.engines import transfers
from backend.schemas import Digest, Id, Input

US = 1_000_000


class FactPremise(Input):
    kind: Literal["fact"] = "fact"
    feed: Digest
    fact: Id
    # exact: the version read. content: same digest before the first ".", so a source may renew
    # its observation of unchanged bytes. any: whatever the source currently says.
    match: Literal["exact", "content", "any"] = "exact"
    version: Id | None = None

    @model_validator(mode="after")
    def pinned(self):
        if (self.version is None) != (self.match == "any"):
            raise ValueError("version_required_unless_match_any")
        return self

    def key(self):
        return f"f {self.feed} {self.fact}"


class ClaimPremise(Input):
    kind: Literal["claim"]
    claim: Id
    statement_sha256: Digest | None = None

    def key(self):
        return "c " + self.claim


Premise = Annotated[FactPremise | ClaimPremise, Field(discriminator="kind")]


class Rule(Input):
    """Any complete support suffices. Every exclusion must be an observed absence."""

    statement_sha256: Digest
    supports: list[Annotated[list[Premise], Field(min_length=1, max_length=32)]] = Field(
        min_length=1, max_length=16
    )
    excludes: list[FactPremise] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def distinct_premises(self):
        for group in [*self.supports, self.excludes]:
            keys = [p.key() for p in group]
            if len(set(keys)) != len(keys):
                raise ValueError("duplicate_premise")
        if {p.key() for p in self.excludes} & {p.key() for g in self.supports for p in g}:
            raise ValueError("inconsistent_exclusions")
        return self

    def parents(self):
        return {p.key() for g in self.supports for p in g} | {p.key() for p in self.excludes}


def fact_literal(premise, row):
    """yes, no or unknown for one premise. `row` is None when the source said nothing."""
    if row is None or row["state"] not in ("present", "absent"):
        return "unknown"
    if premise.match == "exact" and row["version"] != premise.version:
        return "unknown"
    if premise.match == "content" and (
        row["version"].split(".", 1)[0] != premise.version.split(".", 1)[0]
    ):
        return "unknown"
    return "yes" if row["state"] == "present" else "no"


def claim_literal(premise, claim):
    if claim is None:
        return "unknown"
    pin = premise.statement_sha256
    if pin is None:
        return {"supported": "yes", "contradicted": "no"}.get(claim["status"], "unknown")
    state = claim["statements"].get(pin)
    if state == "contradicted":
        return "no"
    # A pinned statement is usable only while no different statement is supported too.
    return "yes" if state == "supported" and claim["status"] == "supported" else "unknown"


def literal(premise, facts, claims):
    if premise.kind == "fact":
        return fact_literal(premise, facts.get(premise.key()))
    return claim_literal(premise, claims.get(premise.claim))


def branch_status(rule, facts, claims):
    """Three-valued rule evaluation, the same truth table as Recheck claims."""
    excluded = [literal(p, facts, claims) for p in rule.excludes]
    groups = [[literal(p, facts, claims) for p in g] for g in rule.supports]
    if "yes" in excluded or all("no" in g for g in groups):
        return "contradicted"
    if all(x == "no" for x in excluded) and any(all(x == "yes" for x in g) for g in groups):
        return "supported"
    return "recheck"


def combine(branches):
    """Claim status and the best status of each distinct statement. Input: (statement, status)."""
    strength = {"contradicted": 0, "recheck": 1, "supported": 2}
    statements = {}
    for statement, status in branches:
        if status == "withdrawn":
            continue
        if strength[status] > strength.get(statements.get(statement), -1):
            statements[statement] = status
    supported = sum(s == "supported" for s in statements.values())
    if supported > 1:
        status = "contested"
    elif supported:
        status = "supported"
    elif statements and all(s == "contradicted" for s in statements.values()):
        status = "contradicted"
    else:
        status = "recheck"
    return {"status": status, "statements": dict(sorted(statements.items()))}


def recompute(facts, branches):
    """Reference semantics: evaluate every branch once in dependency order.

    facts: {key: {"state", "version"} | None}. branches: {(claim, branch): Rule or None}, None
    for a withdrawn branch. Returns ({(claim, branch): status}, {claim: combined}).
    """
    by_claim = {}
    for claim, branch in branches:
        by_claim.setdefault(claim, []).append(branch)
    graph = {
        c: {
            p[2:]
            for b in names
            if branches[c, b] is not None
            for p in branches[c, b].parents()
            if p.startswith("c ")
        }
        for c, names in by_claim.items()
    }
    statuses, claims = {}, {}
    for claim in transfers.order(graph):
        for branch in by_claim.get(claim, ()):
            rule = branches[claim, branch]
            statuses[claim, branch] = (
                "withdrawn" if rule is None else branch_status(rule, facts, claims)
            )
        claims[claim] = combine(
            (branches[claim, b].statement_sha256 if branches[claim, b] else "", statuses[claim, b])
            for b in by_claim.get(claim, ())
        )
    return statuses, claims


def descendants(sources, edges):
    """{source: nodes reachable from it, itself included}, from (parent, child) pairs.

    Each node carries a bit set of the sources that reach it, so shared branches are walked together.
    """
    children = {}
    for parent, child in edges:
        children.setdefault(parent, set()).add(child)
    masks = {source: 1 << i for i, source in enumerate(sources)}
    queue = deque(masks)
    waiting = set(masks)
    while queue:
        node = queue.popleft()
        waiting.discard(node)
        for child in children.get(node, ()):
            merged = masks.get(child, 0) | masks[node]
            if merged != masks.get(child, 0):
                masks[child] = merged
                if child not in waiting:
                    waiting.add(child)
                    queue.append(child)
    return {s: [n for n, m in masks.items() if m >> i & 1] for i, s in enumerate(sources)}


def agenda(sources, budget):
    """Greedy cost-aware order for resolving uncertain premises. A heuristic, not an optimum.

    sources: {key: {"cost": int >= 1, "claims": {claim: weight}}}. A claim's weight is counted
    once, for the first selected source that reaches it, so shared descendants are not inflated.
    """
    chosen, spent, reached, deferred = [], 0, set(), []

    def gain(key):
        return sum(w for c, w in sources[key]["claims"].items() if c not in reached)

    # A gain only shrinks as claims are reached, so an outdated one is an upper bound: only the
    # best candidate has to be computed again.
    heap = [(-gain(k) / v["cost"], k) for k, v in sources.items()]
    heapify(heap)
    while heap:
        old, key = heappop(heap)
        item = sources[key]
        if spent + item["cost"] > budget:
            deferred.append(key)
            continue
        weight = gain(key)
        if -weight / item["cost"] > old:
            heappush(heap, (-weight / item["cost"], key))
            continue
        chosen.append(
            {
                "source": key,
                "cost": item["cost"],
                "new_weight": weight,
                "claims": len(item["claims"]),
            }
        )
        spent += item["cost"]
        reached.update(item["claims"])
    return {"order": chosen, "spent": spent, "deferred": sorted(deferred)}
