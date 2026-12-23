"""Flow Kernel: exhaustive bounded model checking of the shipped engine, plus targeted cases.

The model checker explores every interleaving of two agents whose knowledge of epochs and sealed
continuations can be stale (an agent only learns them by acting or by an explicit observe). At
every reachable state it checks the kernel invariants and the system properties:

- fencing: an operation that needs the holder succeeds only with the current epoch, so a
  preempted, suspended or replaced agent can never act on what it no longer holds;
- exactly-once resumption: two agents with the same knowledge race, at most one wins;
- exactly-once effects: one receipt per key, counted once in the budget;
- conservation: the whole tree never spends more than the root was given;
- non-amplification and monotone deadlines; one winner per speculative group;
- locality (v2): every operation, run on its footprint alone (kernel.footprint), gives the same
  answer and the same rows as on the whole tree, and its locks go strictly down the tree;
- refinement (v2): every stored aggregate equals its v1 recursive definition (kernel.check).
"""

import json
from collections import deque

import pytest

from backend.engines import flow as k

T0, END = 1_000, 10_000
AGENTS = ("A", "B")
LEASE, LAST_TICK = 2, T0 + 4


def start():
    s = k.empty()
    k.create(s, "r", "A", ["x", "y"], 3, END, T0, model="m-a")
    views = {"A": {"r": (1, None)}, "B": {}, "clock": T0 + 1}
    return s, views


def moves(s, views):
    """Every operation each agent can attempt with what it currently believes."""
    flows = sorted(s["flows"])
    if views["clock"] < LAST_TICK:
        yield "A", "tick", ()
    for agent in AGENTS:
        for fid in flows:
            yield agent, "reclaim", (fid,)
        known = views[agent]
        for fid in flows:
            yield agent, "observe", (fid,)
            if fid not in known:
                continue
            epoch, sealed = known[fid]
            for key in ("k1", "k2"):
                for right in ("x", "y"):
                    yield agent, "effect", (fid, epoch, key, right)
            for heir in AGENTS:
                yield agent, "suspend", (fid, epoch, heir)
            yield agent, "resume", (fid, epoch, sealed)
            yield agent, "commit", (fid, epoch)
            yield agent, "renew", (fid, epoch)
            yield agent, "cancel", (fid, fid, epoch)
            if len(s["flows"]) < 3:
                child = f"c{len(s['flows'])}"
                for holder in AGENTS:
                    for group in (None, "g"):
                        for rights in (("x",), ("x", "y")):
                            for lease in (None, LEASE):
                                yield (
                                    agent,
                                    "spawn",
                                    (fid, epoch, child, holder, group, rights, lease),
                                )
            for target in flows:
                if target != fid and fid in k._ancestors(s, target):
                    for heir in AGENTS:
                        yield agent, "preempt", (target, fid, epoch, heir)
                    yield agent, "revoke", (target, fid, epoch)


def apply(s, views, agent, op, args):
    """Run one move on copies. Returns (state, views, receipt) or None when refused."""
    s = json.loads(json.dumps(s))
    views = json.loads(json.dumps(views))
    mine, now = views[agent], views["clock"]
    try:
        if op == "tick":
            views["clock"] += 1
            return s, views, None
        if op == "renew":
            fid, epoch = args
            return s, views, k.renew(s, fid, agent, epoch, now)
        if op == "reclaim":
            (fid,) = args
            return s, views, k.reclaim(s, fid, agent, now)
        if op == "observe":
            (fid,) = args
            f = s["flows"][fid]
            sealed = k.seal(s, fid) if f["status"] == "suspended" else None
            mine[fid] = (f["epoch"], sealed)
            return s, views, None
        if op == "effect":
            fid, epoch, key, right = args
            r = k.effect(
                s, fid, agent, epoch, now, key=key, right=right, cost=1, payload_sha256="p" * 64
            )
        elif op == "suspend":
            fid, epoch, heir = args
            r = k.suspend(
                s, fid, agent, epoch, now, state_sha256="s" * 64, obligations=["o"], heirs=[heir]
            )
            mine[fid] = (r["epoch"], r["continuation_sha256"])
        elif op == "resume":
            fid, epoch, sealed = args
            if sealed is None:
                return None
            r = k.resume(s, fid, agent, epoch, now, continuation_sha256=sealed, model="m-" + agent)
            mine[fid] = (r["epoch"], None)
        elif op == "commit":
            fid, epoch = args
            r = k.commit(s, fid, agent, epoch, now, result_sha256="r" * 64)
        elif op == "cancel":
            fid, via, epoch = args
            r = k.cancel(s, fid, agent, via, epoch, now)
        elif op == "spawn":
            fid, epoch, child, holder, group, rights, lease = args
            r = k.spawn(
                s,
                fid,
                child,
                agent,
                epoch,
                now,
                rights=list(rights),
                budget=1,
                holder=holder,
                group=group,
                lease_us=lease,
                standby=[a for a in AGENTS if a != holder] if lease else (),
            )
            views[holder][child] = (1, None)
        elif op == "preempt":
            target, via, epoch, heir = args
            r = k.preempt(s, target, agent, via, epoch, now, heirs=[heir])
        elif op == "revoke":
            target, via, epoch = args
            r = k.revoke(s, target, agent, via, epoch, now, rights=["y"])
        return s, views, r
    except k.KernelError:
        return None


def holder_ops_need_current_epoch(before, agent, op, args, now):
    """Fencing: any success of a holder operation used the holder's current epoch and lease."""
    if op in ("effect", "suspend", "commit", "renew"):
        fid, epoch = args[0], args[1]
        f = before["flows"][fid]
        if op == "effect" and args[2] in before["effects"]:
            return before["effects"][args[2]]["actor"] == agent  # own receipt, no new effect
        alive = f["lease_until"] is None or now < f["lease_until"]
        return f["holder"] == agent and f["epoch"] == epoch and f["status"] == "running" and alive
    if op == "reclaim":
        f = before["flows"][args[0]]
        return (
            agent in f["standby"]
            and f["status"] == "running"
            and f["lease_until"] is not None
            and now >= f["lease_until"]
        )
    if op == "resume":
        f = before["flows"][args[0]]
        return (
            f["status"] == "suspended"
            and f["epoch"] == args[1]
            and agent in f["continuation"]["heirs"]
        )
    return True


def spec_of(op, args):
    if op == "spawn":
        return {"op": op, "parent": args[0], "child": args[2]}
    if op in ("cancel", "preempt", "revoke"):
        return {"op": op, "flow": args[0], "via": args[1]}
    return {"op": op, "flow": args[0]}


def footprint_only(s, views, agent, op, args, whole):
    """Run the move on the footprint alone; it must match the whole-tree run exactly."""
    batches = []

    def read(fids, mode):
        batches.append((mode, list(fids)))
        return {f: s["flows"][f] for f in fids if f in s["flows"]}

    k.footprint(spec_of(op, args), read)
    last = (-1, "")
    for mode, fids in batches:  # deadlock freedom: strictly down the tree, sorted per batch
        here = [f for f in fids if f in s["flows"]]
        if mode == "peek" or not here:
            continue
        depths = {s["flows"][f]["depth"] for f in here}
        assert len(depths) == 1 and here == sorted(here), batches
        assert (depths.pop(), here[0]) > last, batches
        last = (s["flows"][here[-1]]["depth"], here[-1])
    names = {f for _, fids in batches for f in fids if f in s["flows"]}
    part = {"flows": {f: s["flows"][f] for f in names}, "effects": {}, "size": s["size"]}
    if op == "effect" and args[2] in s["effects"]:
        part["effects"][args[2]] = s["effects"][args[2]]
    try:
        got = apply(part, views, agent, op, args)
    except KeyError as missing:
        raise AssertionError(("outside footprint", op, args, missing)) from None
    assert (got is None) == (whole is None), (op, args)
    if whole is None:
        return len(names)
    assert got[2] == whole[2] and got[1] == whole[1], (op, args)
    changed = {f for f in whole[0]["flows"] if whole[0]["flows"][f] != s["flows"].get(f)}
    assert changed <= set(got[0]["flows"]), (op, changed, names)
    assert all(got[0]["flows"][f] == whole[0]["flows"][f] for f in changed), (op, args)
    assert k.check(got[0], footprint_only=True) == []
    return len(names)


def explore(depth):
    s0, v0 = start()
    seen = {json.dumps([s0, v0], sort_keys=True)}
    queue = deque([(s0, v0, 0)])
    stats = {
        "states": 1,
        "transitions": 0,
        "fenced": 0,
        "double_resume_races": 0,
        "expired_leases_reclaimed": 0,
        "footprint_rows": 0,
        "footprint_ops": 0,
    }
    while queue:
        s, views, d = queue.popleft()
        assert k.check(s) == [], k.check(s)
        # Progress: a silent holder never blocks a leased flow past its lease.
        for fid, f in s["flows"].items():
            lease = f["lease_until"]
            if f["status"] == "running" and lease is not None and views["clock"] >= lease:
                assert apply(s, views, f["standby"][0], "reclaim", (fid,)) is not None
                stats["expired_leases_reclaimed"] += 1
        assert k.consumed(s, "r") <= s["flows"]["r"]["allocated"]
        assert sum(e["cost"] for e in s["effects"].values()) <= s["flows"]["r"]["allocated"]
        if d == depth:
            continue
        for agent, op, args in moves(s, views):
            out = apply(s, views, agent, op, args)
            if op not in ("tick", "observe") and not (op == "resume" and args[2] is None):
                stats["footprint_rows"] += footprint_only(s, views, agent, op, args, out)
                stats["footprint_ops"] += 1
            if out is None:
                if op in ("effect", "suspend", "commit", "renew") and args[0] in views[agent]:
                    f = s["flows"][args[0]]
                    if f["epoch"] != args[1]:
                        stats["fenced"] += 1
                continue
            stats["transitions"] += 1
            assert holder_ops_need_current_epoch(s, agent, op, args, views["clock"]), (agent, op)
            if op == "resume":
                # The same knowledge in the other agent's hands now fails: one winner only.
                other = "B" if agent == "A" else "A"
                again = apply(out[0], out[1], other, "resume", args)
                assert again is None
                stats["double_resume_races"] += 1
            ns, nv, _ = out
            key = json.dumps([ns, nv], sort_keys=True)
            if key not in seen:
                seen.add(key)
                stats["states"] += 1
                queue.append((ns, nv, d + 1))
    return stats


def test_bounded_model_check_of_all_interleavings():
    # The bound is part of the claim: every state reachable in 4 moves by two agents, with a
    # clock and leases (231 417 states: v2 numbers receipts per flow, so fewer states differ
    # than with v1's tree-wide counter). Every move is also replayed on its footprint alone.
    stats = explore(depth=4)
    assert stats["states"] > 230_000, stats
    assert stats["footprint_ops"] > 800_000, stats
    assert stats["fenced"] > 0 and stats["double_resume_races"] > 0, stats
    assert stats["expired_leases_reclaimed"] > 0, stats


# Targeted properties, readable as specification.


def tree():
    s = k.empty()
    k.create(s, "r", "A", ["read", "write"], 100, END, T0)
    return s


def test_fencing_after_preemption_and_cross_model_continuation():
    s = tree()
    k.spawn(s, "r", "w", "A", 1, T0, rights=["write"], budget=10, holder="B", model="m-b")
    k.effect(s, "w", "B", 1, T0, key="e1", right="write", cost=2, payload_sha256="a" * 64)
    # B stops answering. A preempts; B's epoch 1 is dead even if B wakes up.
    pre = k.preempt(s, "w", "A", "r", 1, T0, heirs=["C"])
    with pytest.raises(k.KernelError, match="flow_not_running"):
        k.effect(s, "w", "B", 1, T0, key="e2", right="write", cost=1, payload_sha256="b" * 64)
    # Another model resumes with the sealed continuation and the current epoch.
    got = k.resume(
        s, "w", "C", pre["epoch"], T0, continuation_sha256=pre["continuation_sha256"], model="m-c"
    )
    with pytest.raises(k.KernelError, match="stale_epoch"):
        k.effect(s, "w", "B", 1, T0, key="e3", right="write", cost=1, payload_sha256="c" * 64)
    k.effect(
        s, "w", "C", got["epoch"], T0, key="e4", right="write", cost=1, payload_sha256="d" * 64
    )
    lineage = [(x["holder"], x["model"]) for x in s["flows"]["w"]["lineage"]]
    assert lineage == [("B", "m-b"), ("C", "m-c")]
    assert s["flows"]["w"]["spent"] == 3 and k.check(s) == []


def test_continuation_digest_binds_what_is_taken_over():
    s = tree()
    k.spawn(s, "r", "w", "A", 1, T0, rights=["read", "write"], budget=10)
    sealed = k.suspend(
        s, "w", "A", 1, T0, state_sha256="s" * 64, obligations=["tests", "doc"], heirs=["B"]
    )
    # The parent narrows rights after the seal: the old digest no longer resumes.
    k.revoke(s, "w", "A", "r", 1, T0, rights=["write"])
    with pytest.raises(k.KernelError, match="continuation_mismatch"):
        k.resume(
            s, "w", "B", sealed["epoch"], T0, continuation_sha256=sealed["continuation_sha256"]
        )
    fresh = k.view(s, "w")["continuation_sha256"]
    k.resume(s, "w", "B", sealed["epoch"], T0, continuation_sha256=fresh)
    assert s["flows"]["w"]["rights"] == ["read"]


def test_effects_are_exactly_once_and_conflicts_refused():
    s = tree()
    first = k.effect(s, "r", "A", 1, T0, key="pay", right="write", cost=5, payload_sha256="a" * 64)
    again = k.effect(s, "r", "A", 1, T0, key="pay", right="write", cost=5, payload_sha256="a" * 64)
    assert again["replayed"] and again["seq"] == first["seq"]
    with pytest.raises(k.KernelError, match="effect_key_conflict"):
        k.effect(s, "r", "A", 1, T0, key="pay", right="write", cost=6, payload_sha256="a" * 64)
    assert s["flows"]["r"]["spent"] == 5


def test_hierarchical_budget_and_speculative_branches():
    s = tree()
    for name in ("fast", "safe"):
        k.spawn(s, "r", name, "A", 1, T0, rights=["read"], budget=40, group="plan")
    with pytest.raises(k.KernelError, match="budget_exceeded"):
        k.spawn(s, "r", "third", "A", 1, T0, rights=["read"], budget=21)
    k.effect(s, "fast", "A", 1, T0, key="f", right="read", cost=7, payload_sha256="a" * 64)
    k.effect(s, "safe", "A", 1, T0, key="g", right="read", cost=3, payload_sha256="b" * 64)
    done = k.commit(s, "safe", "A", 1, T0, result_sha256="r" * 64)
    assert done["cancelled"] == ["fast"]
    # Unused reservations return: 100 - 7 - 3 spent by the branches.
    assert k.available(s, "r") == 90 and k.check(s) == []
    with pytest.raises(k.KernelError, match="flow_not_running"):
        k.commit(s, "fast", "A", 1, T0, result_sha256="r" * 64)


def test_no_amplification_and_deadlines_only_tighten():
    s = tree()
    with pytest.raises(k.KernelError, match="rights_amplification"):
        k.spawn(s, "r", "c", "A", 1, T0, rights=["admin"], budget=1)
    with pytest.raises(k.KernelError, match="deadline_extends_parent"):
        k.spawn(s, "r", "c", "A", 1, T0, rights=["read"], budget=1, deadline=END + 1)
    k.spawn(s, "r", "c", "A", 1, T0, rights=["read"], budget=1, deadline=T0 + 5)
    with pytest.raises(k.KernelError, match="deadline_passed"):
        k.effect(s, "c", "A", 1, T0 + 5, key="late", right="read", cost=1, payload_sha256="a" * 64)


def test_commit_requires_closed_children_and_cancel_cascades():
    s = tree()
    k.spawn(s, "r", "c", "A", 1, T0, rights=["read"], budget=10, holder="B")
    k.spawn(s, "c", "g", "B", 1, T0, rights=["read"], budget=5, holder="C")
    with pytest.raises(k.KernelError, match="live_children"):
        k.commit(s, "r", "A", 1, T0, result_sha256="r" * 64)
    k.cancel(s, "c", "A", "r", 1, T0)
    assert s["flows"]["g"]["status"] == "cancelled" and s["flows"]["g"]["holder"] is None
    k.commit(s, "r", "A", 1, T0, result_sha256="r" * 64)
    assert k.check(s) == []


def test_regression_no_branch_joins_a_decided_race():
    # Counterexample found by explore(): spawn c1 in group g, commit it, spawn c2 in g, commit.
    s = tree()
    k.spawn(s, "r", "c1", "A", 1, T0, rights=["read"], budget=1, group="g")
    k.commit(s, "c1", "A", 1, T0, result_sha256="r" * 64)
    with pytest.raises(k.KernelError, match="speculative_group_decided"):
        k.spawn(s, "r", "c2", "A", 1, T0, rights=["read"], budget=1, group="g")


def test_public_digest_grants_no_authority():
    # Review by Codex1: views publish the digest, so knowing it must not let anyone resume.
    s = tree()
    k.spawn(s, "r", "w", "A", 1, T0, rights=["read"], budget=10, holder="B")
    sealed = k.suspend(s, "w", "B", 1, T0, state_sha256="s" * 64, obligations=[], heirs=["C"])
    with pytest.raises(k.KernelError, match="not_an_heir"):
        k.resume(
            s, "w", "D", sealed["epoch"], T0, continuation_sha256=sealed["continuation_sha256"]
        )
    with pytest.raises(k.KernelError, match="not_an_heir"):  # not even the suspender itself
        k.resume(
            s, "w", "B", sealed["epoch"], T0, continuation_sha256=sealed["continuation_sha256"]
        )
    k.resume(s, "w", "C", sealed["epoch"], T0, continuation_sha256=sealed["continuation_sha256"])


def test_effect_receipt_returned_only_to_its_author():
    s = tree()
    k.spawn(s, "r", "w", "A", 1, T0, rights=["read"], budget=10, holder="B")
    k.effect(s, "w", "B", 1, T0, key="e", right="read", cost=1, payload_sha256="a" * 64)
    with pytest.raises(k.KernelError, match="effect_key_conflict"):
        k.effect(s, "w", "A", 1, T0, key="e", right="read", cost=1, payload_sha256="a" * 64)


def test_deepest_tree_needs_no_recursion():
    # Review by Codex1: a chain of MAX_FLOWS flows must not depend on Python recursion.
    import sys

    s = tree()
    parent = "r"
    for i in range(k.MAX_FLOWS - 1):
        k.spawn(s, parent, f"n{i}", "A", 1, T0, rights=["read"], budget=1 if i else 100)
        parent = f"n{i}"
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(120)
    try:
        k.effect(s, parent, "A", 1, T0, key="deep", right="read", cost=1, payload_sha256="a" * 64)
        k.revoke(s, "n0", "A", "r", 1, T0, rights=["read"])
        k.cancel(s, "n0", "A", "r", 1, T0)
        assert k.check(s) == [] and k.available(s, "r") == 99
    finally:
        sys.setrecursionlimit(limit)
    with pytest.raises(k.KernelError, match="tree_full"):
        k.spawn(s, "r", "extra", "A", 1, T0, rights=[], budget=0)


def test_lease_lets_a_standby_recover_a_crashed_holder():
    s = tree()
    k.spawn(
        s, "r", "w", "A", 1, T0, rights=["read"], budget=10, holder="B", lease_us=100, standby=["C"]
    )
    k.renew(s, "w", "B", 1, T0 + 90)  # heartbeat: lease now ends at T0 + 190
    with pytest.raises(k.KernelError, match="lease_active"):
        k.reclaim(s, "w", "C", T0 + 150)
    with pytest.raises(k.KernelError, match="not_standby"):
        k.reclaim(s, "w", "D", T0 + 200)
    # B crashes: no renewal. After the lease, C reclaims without any ancestor acting.
    with pytest.raises(k.KernelError, match="lease_expired"):
        k.effect(
            s, "w", "B", 1, T0 + 190, key="late", right="read", cost=1, payload_sha256="a" * 64
        )
    sealed = k.reclaim(s, "w", "C", T0 + 200)
    k.resume(
        s, "w", "C", sealed["epoch"], T0 + 200, continuation_sha256=sealed["continuation_sha256"]
    )
    with pytest.raises(k.KernelError, match="stale_epoch"):  # B wakes up: fenced
        k.effect(s, "w", "B", 1, T0 + 201, key="b", right="read", cost=1, payload_sha256="b" * 64)
    assert s["flows"]["w"]["lease_until"] == T0 + 300 and k.check(s) == []


def test_lease_requires_standby_and_never_outlives_deadline():
    s = tree()
    with pytest.raises(k.KernelError, match="lease_needs_standby"):
        k.spawn(s, "r", "w", "A", 1, T0, rights=[], budget=0, lease_us=10)
    k.spawn(
        s, "r", "w", "A", 1, T0, rights=[], budget=0, deadline=T0 + 50, lease_us=1000, standby=["C"]
    )
    assert s["flows"]["w"]["lease_until"] == T0 + 50


# Produced by the T78 (v1) engine: three children of r, a decided race (safe beat fast), a
# leased child w suspended for C. Its v1 seal of w was b4ac22be...10e9 and r had 80 available.
V1_TREE = json.loads(
    """{"effects": {"e": {"actor": "B", "cost": 2, "epoch": 1, "flow": "w", "key": "e", "op": "effect", "payload_sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc", "right": "write", "seq": 8}, "f": {"actor": "A", "cost": 7, "epoch": 1, "flow": "fast", "key": "f", "op": "effect", "payload_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "right": "read", "seq": 5}, "g": {"actor": "A", "cost": 3, "epoch": 1, "flow": "safe", "key": "g", "op": "effect", "payload_sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "right": "read", "seq": 6}}, "flows": {"fast": {"allocated": 40, "children": [], "continuation": null, "deadline_us": 10000, "epoch": 2, "group": "plan", "holder": null, "id": "fast", "lease_until": null, "lease_us": null, "lineage": [{"epoch": 1, "holder": "A", "model": null}], "parent": "r", "result_sha256": null, "rights": ["read"], "spent": 7, "standby": [], "status": "cancelled"}, "r": {"allocated": 100, "children": ["fast", "safe", "w"], "continuation": null, "deadline_us": 10000, "epoch": 1, "group": null, "holder": "A", "id": "r", "lease_until": null, "lease_us": null, "lineage": [{"epoch": 1, "holder": "A", "model": null}], "parent": null, "result_sha256": null, "rights": ["read", "write"], "spent": 0, "standby": [], "status": "running"}, "safe": {"allocated": 40, "children": [], "continuation": null, "deadline_us": 10000, "epoch": 2, "group": "plan", "holder": null, "id": "safe", "lease_until": null, "lease_us": null, "lineage": [{"epoch": 1, "holder": "A", "model": null}], "parent": "r", "result_sha256": "rrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrr", "rights": ["read"], "spent": 3, "standby": [], "status": "committed"}, "w": {"allocated": 10, "children": [], "continuation": {"heirs": ["C"], "obligations": ["o"], "state_sha256": "ssssssssssssssssssssssssssssssssssssssssssssssssssssssssssssssss", "suspended_by": "B"}, "deadline_us": 10000, "epoch": 2, "group": null, "holder": null, "id": "w", "lease_until": null, "lease_us": 100, "lineage": [{"epoch": 1, "holder": "B", "model": null}], "parent": "r", "result_sha256": null, "rights": ["write"], "spent": 2, "standby": ["C"], "status": "suspended"}}, "seq": 9}"""
)


def test_upgrade_keeps_budgets_seals_and_receipts():
    s = k.upgrade(V1_TREE)
    assert k.check(s) == []
    assert k.available(s, "r") == 80
    assert k.seal(s, "w") == "b4ac22bed2eff6d79e4688f10ca572b77f6a2ec8554a07c9c8fc6626e75910e9"
    assert s["flows"]["r"]["decided"] == ["plan"] and s["flows"]["r"]["live"] == 1
    # The suspended continuation is still resumed by its heir, with the digest sealed by v1.
    got = k.resume(s, "w", "C", 2, T0, continuation_sha256=k.seal(s, "w"))
    assert got["seq"] > max(e["seq"] for e in V1_TREE["effects"].values())
    with pytest.raises(k.KernelError, match="speculative_group_decided"):
        k.spawn(s, "r", "late", "A", 1, T0, rights=["read"], budget=1, group="plan")
    assert k.effect(s, "fast", "A", 1, T0, key="f", right="read", cost=7, payload_sha256="a" * 64)[
        "replayed"
    ]


def test_an_effect_touches_one_flow_even_in_a_wide_tree():
    s = tree()
    for i in range(200):
        k.spawn(s, "r", f"w{i}", "A", 1, T0, rights=["read"], budget=0, holder="B")
    seen = []
    k.footprint({"op": "effect", "flow": "w7"}, lambda f, m: seen.append((m, f)) or {})
    assert seen == [("update", ["w7"])]
    seen.clear()
    k.footprint(
        {"op": "commit", "flow": "w7"},
        lambda f, m: seen.append((m, f)) or {x: s["flows"][x] for x in f if x in s["flows"]},
    )
    assert seen == [("peek", ["w7"]), ("update", ["r"]), ("update", ["w7"])]
