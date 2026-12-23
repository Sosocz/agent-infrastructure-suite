"""The engine against Recheck's truth table and a brute-force fixpoint."""

import random
from itertools import product

import pytest
from pydantic import ValidationError

from backend.engines import conclusions as engine
from backend.engines import recheck

FEED = "f" * 64
A, B = "a" * 64, "b" * 64


def fact(name, version="v1", match="exact"):
    return {"kind": "fact", "feed": FEED, "fact": name, "match": match} | (
        {} if match == "any" else {"version": version}
    )


def rule(supports, excludes=(), statement=A):
    return engine.Rule.model_validate(
        {"statement_sha256": statement, "supports": supports, "excludes": list(excludes)}
    )


def test_branch_truth_table_equals_recheck_claims():
    names = {"yes": "present", "no": "absent", "unknown": "expired"}
    spec = rule([[fact("a"), fact("b")], [fact("c")]], [fact("d")])
    other = recheck.RecheckClaim(supports=[["a", "b"], ["c"]], excludes=["d"])
    for values in product(names, repeat=4):
        states = dict(zip("abcd", (names[v] for v in values), strict=True))
        facts = {f"f {FEED} {k}": {"state": s, "version": "v1"} for k, s in states.items()}
        assert engine.branch_status(spec, facts, {}) == recheck._verdict(other, states)


def test_pins_distinguish_moved_from_refuted():
    exact = engine.FactPremise(feed=FEED, fact="x", version="aa.1")
    content = engine.FactPremise(feed=FEED, fact="x", version="aa.1", match="content")
    loose = engine.FactPremise(feed=FEED, fact="x", match="any")
    renewed = {"state": "present", "version": "aa.2"}
    changed = {"state": "absent", "version": "bb.1"}
    assert [engine.fact_literal(p, renewed) for p in (exact, content, loose)] == [
        "unknown",
        "yes",
        "yes",
    ]
    assert [engine.fact_literal(p, changed) for p in (exact, content, loose)] == [
        "unknown",
        "unknown",
        "no",
    ]
    assert engine.fact_literal(loose, {"state": "expired", "version": "aa.1"}) == "unknown"
    with pytest.raises(ValidationError):
        engine.FactPremise(feed=FEED, fact="x")


def test_competing_statements_are_contested_and_agreement_is_not():
    assert engine.combine([(A, "supported"), (B, "supported")])["status"] == "contested"
    assert engine.combine([(A, "supported"), (A, "supported")])["status"] == "supported"
    assert engine.combine([(A, "contradicted"), (A, "supported")])["statements"] == {A: "supported"}
    assert engine.combine([(A, "contradicted"), (B, "supported")])["status"] == "supported"
    assert engine.combine([(A, "contradicted"), (B, "recheck")])["status"] == "recheck"
    assert engine.combine([(A, "contradicted")])["status"] == "contradicted"
    assert engine.combine([(A, "withdrawn")])["status"] == "recheck"
    pinned = engine.ClaimPremise(kind="claim", claim="q", statement_sha256=A)
    free = engine.ClaimPremise(kind="claim", claim="q")
    contested = engine.combine([(A, "supported"), (B, "supported")])
    replaced = engine.combine([(A, "contradicted"), (B, "supported")])
    unresolved = engine.combine([(A, "recheck"), (B, "supported")])
    assert (
        engine.claim_literal(pinned, contested)
        == engine.claim_literal(free, contested)
        == ("unknown")
    )
    assert (engine.claim_literal(pinned, replaced), engine.claim_literal(free, replaced)) == (
        "no",
        "yes",
    )
    assert engine.claim_literal(pinned, unresolved) == "unknown"


def test_agenda_counts_shared_descendants_once():
    plan = engine.agenda(
        {
            "a": {"cost": 1, "claims": {"x": 10, "y": 10}},
            "b": {"cost": 1, "claims": {"x": 10, "z": 1}},
            "c": {"cost": 5, "claims": {"w": 50}},
        },
        6,
    )
    assert [i["source"] for i in plan["order"]] == ["a", "c"] and plan["deferred"] == ["b"]
    assert plan["order"][0]["new_weight"] == 20 and plan["spent"] == 6


def random_rule(rng, facts, earlier, statement):
    def premise():
        if earlier and rng.random() < 0.6:
            pin = {} if rng.random() < 0.5 else {"statement_sha256": rng.choice((A, B))}
            return {"kind": "claim", "claim": rng.choice(earlier)} | pin
        name = rng.choice(facts)
        match = rng.choice(("exact", "content", "any"))
        return fact(name, rng.choice(("aa.1", "aa.2", "bb.1")), match)

    while True:
        try:
            groups = [
                [premise() for _ in range(rng.randint(1, 3))] for _ in range(rng.randint(1, 3))
            ]
            out = [fact(rng.choice(facts), match="any")] if rng.random() < 0.2 else []
            return rule(groups, out, statement)
        except ValidationError:
            continue


def test_recompute_is_the_unique_fixpoint():
    rng = random.Random(9213)
    for _ in range(150):
        facts = {
            f"f {FEED} {n}": {
                "state": rng.choice(("present", "absent", "expired")),
                "version": rng.choice(("aa.1", "aa.2", "bb.1")),
            }
            for n in "uvwxyz"
        }
        branches, earlier = {}, []
        for i in range(12):
            for b in range(rng.randint(1, 3)):
                withdrawn = rng.random() < 0.1
                branches[f"c{i}", f"b{b}"] = (
                    None if withdrawn else random_rule(rng, "uvwxyz", earlier, rng.choice((A, B)))
                )
            earlier.append(f"c{i}")
        statuses, claims = engine.recompute(facts, branches)
        # Chaotic iteration from an arbitrary start reaches the same assignment on a DAG.
        state = {c: engine.combine([(A, "supported")]) for c in earlier}
        for _ in range(len(earlier) + 1):
            for c in rng.sample(earlier, len(earlier)):
                state[c] = engine.combine(
                    (r.statement_sha256, engine.branch_status(r, facts, state))
                    for (name, _), r in branches.items()
                    if name == c and r is not None
                )
        assert state == claims
        assert all((s == "withdrawn") == (branches[k] is None) for k, s in statuses.items())


def test_agenda_matches_the_plain_greedy_order_and_scales():
    from random import Random
    from time import perf_counter

    def plain(sources, budget):
        order, spent, reached, left = [], 0, set(), dict(sources)
        while fit := [k for k in sorted(left) if spent + left[k]["cost"] <= budget]:

            def gain(k):
                return sum(w for c, w in left[k]["claims"].items() if c not in reached)

            best = max(fit, key=lambda k: gain(k) / left[k]["cost"])
            order.append((best, gain(best)))
            item = left.pop(best)
            spent += item["cost"]
            reached.update(item["claims"])
        return order

    rng = Random(3)
    for _ in range(200):
        nodes = [f"n{i}" for i in range(12)]
        edges = [tuple(rng.sample(nodes, 2)) for _ in range(rng.randint(0, 25))]
        reach = engine.descendants(nodes[:5], edges)
        for start in nodes[:5]:
            seen, stack = {start}, [start]
            while stack:
                here = stack.pop()
                new = {b for a, b in edges if a == here} - seen
                seen |= new
                stack += new
            assert set(reach[start]) == seen
        sources = {
            s: {"cost": rng.randint(1, 3), "claims": {n: 1 + int(n[1:]) % 4 for n in reach[s]}}
            for s in reach
        }
        budget = rng.randint(0, 10)
        got = engine.agenda(sources, budget)["order"]
        assert [(o["source"], o["new_weight"]) for o in got] == plain(sources, budget)
    chain = [(f"c{i}", f"c{i + 1}") for i in range(2000)] + [(f"s{i}", "c0") for i in range(256)]
    start = perf_counter()
    reach = engine.descendants([f"s{i}" for i in range(256)], chain)
    engine.agenda({s: {"cost": 1, "claims": dict.fromkeys(c, 1)} for s, c in reach.items()}, 300)
    assert perf_counter() - start < 3
