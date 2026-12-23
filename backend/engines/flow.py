"""Flow Kernel: one formal core for the agentic OS, virtual environments and inter-AI continuations.

A flow is an agent process. Flows form a tree. Each flow carries:

- a holder and a fencing epoch. Every change of holder increments the epoch, and every effect must
  present the current epoch: a preempted or replaced holder (another model, a crashed run) can
  never act again (fencing tokens);
- attenuable capabilities. A child receives a subset of its parent's rights (no amplification),
  and a revocation removes a right from a whole subtree (seL4-style derivation tree);
- a hierarchical budget reservation. A live child reserves its whole allocation in its parent, a
  closed child returns what it did not consume, so a subtree can never spend more than its root
  was given (escrow, O'Neil 1986);
- a deadline that can only tighten downwards;
- an optional speculative group. Sibling branches race, the first one to commit cancels the others
  and their unused budget returns to the parent;
- a typed continuation. Suspending seals a content-addressed record (state digest, open
  obligations, rights, remaining budget, deadline, lineage). Another agent, possibly another
  model, resumes only by presenting the exact digest and the current epoch: at most one resumer
  wins, and it knows exactly what it took over.

Effects carry idempotency keys: a retried effect returns its first receipt and is counted once.
The kernel decides authority and accounting. It runs no code, and does not judge whether an
effect happened outside: a virtual environment is the set of rights and budget mounted in a
flow, not an isolation mechanism. Isolation of execution belongs to the runtime that enforces
these decisions.

Locality (v2). Every flow stores the aggregates its operations need: `held` (what its children
reserve or consumed), `live` (live children), `groups` and `decided` (speculative races), `path`
and `depth` (its ancestors, immutable). An operation therefore reads and writes only the flows
named by `footprint`, never the whole tree. The storage keeps one row per flow and locks exactly
that footprint, top-down, so operations on disjoint flows run in parallel. `check` recomputes
every aggregate from its recursive definition, so the bounded model checker verifies that the
aggregates refine the v1 definitions, and the tests verify that running an operation on its
footprint alone gives the same result as running it on the whole tree.

All functions are pure over a JSON state and the server time `now` (microseconds): the
PostgreSQL module, the model checker and the tests run this same code.
"""

from copy import deepcopy

from backend.canonical import ascii_digest

LIVE = ("running", "suspended")
CLOSED = ("committed", "cancelled")
MAX_FLOWS = 512


class KernelError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def digest(value):
    return ascii_digest(value)


def empty():
    """`size` counts the flows of the whole tree, also when `flows` holds only a footprint."""
    return {"flows": {}, "effects": {}, "size": 0}


def _flow(state, fid):
    flow = state["flows"].get(fid)
    if flow is None:
        raise KernelError(404, "flow_not_found")
    return flow


def _subtree(state, fid, follow=lambda flow: True):
    """Preorder of fid and the descendants reached through children accepted by follow.

    Iterative: a chain of MAX_FLOWS flows never approaches Python's recursion limit.
    """
    flows, order, stack = state["flows"], [], [fid]
    while stack:
        node = stack.pop()
        order.append(node)
        stack.extend(c for c in reversed(flows[node]["children"]) if follow(flows[c]))
    return order


def consumed(state, fid):
    """What a flow and its closed descendants spent; live children count their reservation."""
    flow = state["flows"][fid]
    return flow["spent"] + flow["held"]


def available(state, fid):
    flow = state["flows"][fid]
    return flow["allocated"] - consumed(state, fid)


def _consumed_by_definition(state, fid):
    """The v1 recursive definition, kept as the reference the aggregates must refine."""
    flows, total = state["flows"], {}
    for node in reversed(_subtree(state, fid, lambda f: f["status"] in CLOSED)):
        f = flows[node]
        total[node] = f["spent"] + sum(
            total[c] if flows[c]["status"] in CLOSED else flows[c]["allocated"]
            for c in f["children"]
        )
    return total[fid]


def _holder(flow, actor, epoch, now):
    if flow["status"] != "running":
        raise KernelError(409, "flow_not_running")
    if flow["holder"] != actor or flow["epoch"] != epoch:
        raise KernelError(409, "stale_epoch")
    if now >= flow["deadline_us"]:
        raise KernelError(409, "deadline_passed")
    if flow["lease_until"] is not None and now >= flow["lease_until"]:
        raise KernelError(409, "lease_expired")


def _lease(flow, now):
    if flow["lease_us"] is not None:
        flow["lease_until"] = min(now + flow["lease_us"], flow["deadline_us"])


def _ancestors(state, fid):
    """fid and its ancestors, nearest first. Stored at spawn: the tree shape never changes."""
    flow = state["flows"][fid]
    return [fid, *reversed(flow["path"])]


def _controller(state, fid, actor, via, epoch, now):
    """The holder of the flow itself or of a running ancestor, at its current epoch."""
    if via not in _ancestors(state, fid):
        raise KernelError(403, "not_an_ancestor")
    _holder(_flow(state, via), actor, epoch, now)


def _log(flow, op, actor, **extra):
    """Receipts are numbered per flow: no counter is shared by the whole tree."""
    flow["seq"] += 1
    return {"seq": flow["seq"], "op": op, "flow": flow["id"], "actor": actor} | extra


def _new(state, fid, parent, holder, rights, budget, deadline, group, model, lease, standby):
    if fid in state["flows"]:
        raise KernelError(409, "flow_exists")
    if state["size"] >= MAX_FLOWS:
        raise KernelError(409, "tree_full")
    path = [] if parent is None else [*state["flows"][parent]["path"], parent]
    state["size"] += 1
    state["flows"][fid] = {
        "id": fid,
        "parent": parent,
        "path": path,
        "depth": len(path),
        "children": [],
        "holder": holder,
        "epoch": 1,
        "status": "running",
        "rights": sorted(set(rights)),
        "allocated": budget,
        "spent": 0,
        "held": 0,
        "live": 0,
        "groups": {},
        "decided": [],
        "deadline_us": deadline,
        "group": group,
        "continuation": None,
        "result_sha256": None,
        "lineage": [{"epoch": 1, "holder": holder, "model": model}],
        "lease_us": lease,
        "lease_until": None,
        "standby": sorted(set(standby)),
        "seq": 0,
    }
    return state["flows"][fid]


def create(state, fid, holder, rights, budget, deadline, now, model=None):
    if state["size"]:
        raise KernelError(409, "root_exists")
    if deadline <= now:
        raise KernelError(422, "deadline_passed")
    root = _new(state, fid, None, holder, rights, budget, deadline, None, model, None, ())
    return _log(root, "create", holder, epoch=1)


def spawn(
    state,
    parent,
    child,
    actor,
    epoch,
    now,
    *,
    rights,
    budget,
    deadline=None,
    holder=None,
    group=None,
    model=None,
    lease_us=None,
    standby=(),
):
    """Create a child flow. With lease_us, its holder must renew before the lease ends, or a
    standby key may reclaim it: a crashed holder never blocks a flow until its deadline."""
    p = _flow(state, parent)
    if (lease_us is None) != (not standby) or (lease_us is not None and lease_us <= 0):
        raise KernelError(422, "lease_needs_standby")
    _holder(p, actor, epoch, now)
    if not set(rights) <= set(p["rights"]):
        raise KernelError(403, "rights_amplification")
    if budget > available(state, parent):
        raise KernelError(409, "budget_exceeded")
    deadline = p["deadline_us"] if deadline is None else deadline
    if deadline > p["deadline_us"]:
        raise KernelError(422, "deadline_extends_parent")
    if deadline <= now:
        raise KernelError(422, "deadline_passed")
    # Found by the bounded model checker: a branch added after the race was decided could
    # commit too. A decided speculative group accepts no new branch.
    if group is not None and group in p["decided"]:
        raise KernelError(409, "speculative_group_decided")
    flow = _new(
        state,
        child,
        parent,
        holder or actor,
        rights,
        budget,
        deadline,
        group,
        model,
        lease_us,
        standby,
    )
    _lease(flow, now)
    p["children"].append(child)
    p["held"] += budget
    p["live"] += 1
    if group is not None:
        p["groups"].setdefault(group, []).append(child)
    return _log(flow, "spawn", actor, epoch=1, parent=parent, holder=holder or actor)


def effect(state, fid, actor, epoch, now, *, key, right, cost, payload_sha256):
    """Record one external effect under a right, once per key."""
    flow = _flow(state, fid)
    request = {"flow": fid, "right": right, "cost": cost, "payload_sha256": payload_sha256}
    done = state["effects"].get(key)
    if done is not None:
        if {k: done[k] for k in request} != request:
            raise KernelError(409, "effect_key_conflict")
        # Only the agent that caused the effect reads its receipt back; no new effect ever.
        if done["actor"] != actor:
            raise KernelError(409, "effect_key_conflict")
        return done | {"replayed": True}
    _holder(flow, actor, epoch, now)
    if right not in flow["rights"]:
        raise KernelError(403, "right_not_held")
    if cost > available(state, fid):
        raise KernelError(409, "budget_exceeded")
    flow["spent"] += cost
    receipt = _log(flow, "effect", actor, epoch=epoch) | request | {"key": key}
    state["effects"][key] = receipt
    return receipt


def seal(state, fid):
    """Content address of what a resumer takes over."""
    flow = state["flows"][fid]
    body = {
        "flow": fid,
        "epoch": flow["epoch"],
        "continuation": flow["continuation"],
        "rights": flow["rights"],
        "available": available(state, fid),
        "deadline_us": flow["deadline_us"],
        "lineage": flow["lineage"],
        "children": {c: state["flows"][c]["status"] for c in flow["children"]},
        "lease_us": flow["lease_us"],
        "standby": flow["standby"],
    }
    return digest(body)


def suspend(state, fid, actor, epoch, now, *, state_sha256, obligations, heirs=None):
    """Seal the flow. Only the named heirs (default: the suspender) may resume it."""
    flow = _flow(state, fid)
    _holder(flow, actor, epoch, now)
    flow.update(status="suspended", holder=None, epoch=epoch + 1, lease_until=None)
    flow["continuation"] = {
        "state_sha256": state_sha256,
        "obligations": sorted(set(obligations)),
        "suspended_by": actor,
        "heirs": sorted(set(heirs or [actor])),
    }
    sealed = seal(state, fid)
    return _log(flow, "suspend", actor, epoch=flow["epoch"], continuation_sha256=sealed)


def preempt(state, fid, actor, via, epoch, now, *, heirs=None):
    """An ancestor's holder takes a flow away from an unresponsive holder. Its old epoch dies."""
    flow = _flow(state, fid)
    if via == fid:
        raise KernelError(403, "not_an_ancestor")
    _controller(state, fid, actor, via, epoch, now)
    if flow["status"] != "running":
        raise KernelError(409, "flow_not_running")
    previous = flow["continuation"]
    flow.update(status="suspended", holder=None, epoch=flow["epoch"] + 1, lease_until=None)
    flow["continuation"] = {
        "state_sha256": previous["state_sha256"] if previous else None,
        "obligations": previous["obligations"] if previous else [],
        "suspended_by": None,
        "heirs": sorted(set(heirs or [actor])),
    }
    sealed = seal(state, fid)
    return _log(flow, "preempt", actor, epoch=flow["epoch"], continuation_sha256=sealed)


def resume(state, fid, actor, epoch, now, *, continuation_sha256, model=None):
    """Compare-and-set on (epoch, sealed continuation): exactly one resumer wins.

    The digest is public (views show it): it proves what is taken over, never who may take it.
    Authority comes from the sealed heirs list, chosen by the suspender or the preempting ancestor.
    """
    flow = _flow(state, fid)
    if flow["status"] != "suspended":
        raise KernelError(409, "flow_not_suspended")
    if actor not in flow["continuation"]["heirs"]:
        raise KernelError(403, "not_an_heir")
    if flow["epoch"] != epoch:
        raise KernelError(409, "stale_epoch")
    if seal(state, fid) != continuation_sha256:
        raise KernelError(409, "continuation_mismatch")
    if now >= flow["deadline_us"]:
        raise KernelError(409, "deadline_passed")
    flow.update(status="running", holder=actor, epoch=epoch + 1)
    _lease(flow, now)
    flow["lineage"].append({"epoch": epoch + 1, "holder": actor, "model": model})
    return _log(flow, "resume", actor, epoch=flow["epoch"])


def renew(state, fid, actor, epoch, now):
    """The holder extends its lease (never past the deadline). Same epoch: a heartbeat."""
    flow = _flow(state, fid)
    _holder(flow, actor, epoch, now)
    if flow["lease_us"] is None:
        raise KernelError(409, "no_lease")
    _lease(flow, now)
    return _log(flow, "renew", actor, epoch=epoch, lease_until=flow["lease_until"])


def reclaim(state, fid, actor, now):
    """A standby key takes back a flow whose lease ran out. The silent holder's epoch dies;
    the flow is sealed for the standby keys, who resume it with the usual compare-and-set."""
    flow = _flow(state, fid)
    if actor not in flow["standby"]:
        raise KernelError(403, "not_standby")
    if flow["status"] != "running":
        raise KernelError(409, "flow_not_running")
    if flow["lease_until"] is None or now < flow["lease_until"]:
        raise KernelError(409, "lease_active")
    previous = flow["continuation"]
    flow.update(status="suspended", holder=None, epoch=flow["epoch"] + 1, lease_until=None)
    flow["continuation"] = {
        "state_sha256": previous["state_sha256"] if previous else None,
        "obligations": previous["obligations"] if previous else [],
        "suspended_by": None,
        "heirs": flow["standby"],
    }
    sealed = seal(state, fid)
    return _log(flow, "reclaim", actor, epoch=flow["epoch"], continuation_sha256=sealed)


def _close(state, fid, status):
    """Close fid with status and cancel its live descendants (closed subtrees stay closed).

    Bottom-up, so that each closing flow returns its final consumption to its parent.
    """
    flows, order, stack = state["flows"], [], [fid]
    while stack:  # only flows with live children are opened: a footprint loads nothing more
        node = stack.pop()
        order.append(node)
        if flows[node]["live"]:
            stack.extend(c for c in reversed(flows[node]["children"]) if flows[c]["status"] in LIVE)
    for node in reversed(order):
        f = flows[node]
        if f["status"] not in LIVE:
            continue
        f.update(
            status=status if node == fid else "cancelled",
            holder=None,
            epoch=f["epoch"] + 1,
            lease_until=None,
        )
        if f["parent"] is not None:
            p = flows[f["parent"]]
            p["held"] += consumed(state, node) - f["allocated"]
            p["live"] -= 1


def commit(state, fid, actor, epoch, now, *, result_sha256):
    flow = _flow(state, fid)
    _holder(flow, actor, epoch, now)
    if flow["live"]:
        raise KernelError(409, "live_children")
    flow["result_sha256"] = result_sha256
    _close(state, fid, "committed")
    cancelled = []
    if flow["group"] is not None and flow["parent"] is not None:
        p = state["flows"][flow["parent"]]
        p["decided"] = sorted({*p["decided"], flow["group"]})
        for sibling in p["groups"][flow["group"]]:
            if sibling != fid and state["flows"][sibling]["status"] in LIVE:
                _close(state, sibling, "cancelled")
                cancelled.append(sibling)
    return _log(flow, "commit", actor, epoch=flow["epoch"], cancelled=cancelled)


def cancel(state, fid, actor, via, epoch, now):
    flow = _flow(state, fid)
    _controller(state, fid, actor, via, epoch, now)
    if flow["status"] not in LIVE:
        raise KernelError(409, "flow_closed")
    _close(state, fid, "cancelled")
    return _log(flow, "cancel", actor, epoch=flow["epoch"])


def revoke(state, fid, actor, via, epoch, now, *, rights):
    """Remove rights from a flow and every descendant. Never adds one."""
    flow = _flow(state, fid)
    _controller(state, fid, actor, via, epoch, now)
    removed = set(rights)
    for node in _subtree(state, fid):
        f = state["flows"][node]
        f["rights"] = sorted(set(f["rights"]) - removed)
    return _log(flow, "revoke", actor, rights=sorted(removed))


def footprint(spec, read):
    """Lock plan of one operation: the only flows it reads or writes.

    `spec` names the operation as the API does (op, flow, parent, child, via, group).
    `read(fids, mode)` returns {fid: flow} for the requested flows that exist. Modes: "peek"
    reads immutable fields without a lock, "update" and "share" lock. Batches go strictly down
    the tree (each batch is one depth, ids sorted), so two operations never wait in a cycle.
    The caller adds the tree header (spawn) and the effect key (effect), which are outside the
    flow order: the header is locked before any flow, the effect key after its single flow.
    """
    op = spec["op"]
    if op == "spawn":
        read([spec["child"]], "peek")  # an existing id must be refused, not overwritten
        read([spec["parent"]], "update")
        return
    fid = spec["flow"]
    if op in ("effect", "renew"):
        read([fid], "update")
        return
    if op in ("suspend", "resume", "reclaim"):
        got = read([fid], "update")
        if fid in got:
            read(sorted(got[fid]["children"]), "share")  # the seal names their statuses
        return
    peek = read([fid], "peek").get(fid)
    if peek is None:
        return
    path = peek["path"]
    above = set()
    if op != "commit" and spec["via"] in path:
        above.add(spec["via"])
    if op in ("commit", "cancel") and peek["parent"] is not None:
        above.add(peek["parent"])
    rows = {}
    for node in sorted(above, key=path.index):
        rows |= read([node], "update")
    level = [fid]
    if op == "commit" and peek["group"] is not None and peek["parent"] in rows:
        level = sorted({fid, *rows[peek["parent"]]["groups"].get(peek["group"], [])})
    rows |= read(level, "update")
    if fid not in rows:
        return
    if op == "preempt":
        read(sorted(rows[fid]["children"]), "share")
        return
    if op == "commit":
        roots = [s for s in level if s != fid and rows[s]["status"] in LIVE]
    else:
        roots = [fid] if op == "revoke" or rows[fid]["status"] in LIVE else []
    frontier = roots
    while frontier:
        below = sorted(
            c for n in frontier if op == "revoke" or rows[n]["live"] for c in rows[n]["children"]
        )
        got = read(below, "update")
        rows |= got
        frontier = [c for c in below if op == "revoke" or got[c]["status"] in LIVE]


def view(state, fid):
    flow = deepcopy(_flow(state, fid))
    flow["available"] = available(state, fid)
    flow["consumed"] = consumed(state, fid)
    if flow["status"] == "suspended":
        flow["continuation_sha256"] = seal(state, fid)
    return flow


def check(state, footprint_only=False):
    """Kernel invariants. Returns the list of violations (empty when sound).

    With footprint_only, the state holds only some flows of the tree: relations to flows that
    are not loaded, and the recomputation of aggregates, are skipped.
    """
    bad = []
    flows = state["flows"]
    for fid, f in flows.items():
        if (f["holder"] is not None) != (f["status"] == "running"):
            bad.append(("holder_iff_running", fid))
        leased = f["status"] == "running" and f["lease_us"] is not None
        if (f["lease_until"] is not None) != leased:
            bad.append(("lease_iff_running_leased", fid))
        if f["status"] in LIVE and available(state, fid) < 0:
            bad.append(("budget_overdrawn", fid))
        if f["status"] in CLOSED and consumed(state, fid) > f["allocated"]:
            bad.append(("closed_overdrawn", fid))
        if f["status"] in CLOSED and f["live"]:
            bad.append(("live_under_closed", fid))
        p = f["parent"]
        if p is not None and p in flows:
            if not set(f["rights"]) <= set(flows[p]["rights"]):
                bad.append(("rights_amplified", fid))
            if f["deadline_us"] > flows[p]["deadline_us"]:
                bad.append(("deadline_extended", fid))
            if flows[p]["path"] + [p] != f["path"]:
                bad.append(("path_mismatch", fid))
    if footprint_only:
        return bad
    if state["size"] != len(flows):
        bad.append(("size_mismatch", None))
    for fid, f in flows.items():
        kids = [flows[c] for c in f["children"]]
        if f["held"] != _consumed_by_definition(state, fid) - f["spent"]:
            bad.append(("held_mismatch", fid))
        if f["live"] != sum(c["status"] in LIVE for c in kids):
            bad.append(("live_mismatch", fid))
        groups = {}
        for c in kids:
            if c["group"] is not None:
                groups.setdefault(c["group"], []).append(c["id"])
        if groups != f["groups"]:
            bad.append(("groups_mismatch", fid))
        won = sorted({c["group"] for c in kids if c["group"] and c["status"] == "committed"})
        if won != f["decided"]:
            bad.append(("decided_mismatch", fid))
    spent = {}
    for e in state["effects"].values():
        spent[e["flow"]] = spent.get(e["flow"], 0) + e["cost"]
    for fid, f in flows.items():
        if spent.get(fid, 0) != f["spent"]:
            bad.append(("effects_not_spent", fid))
    winners = {}
    for fid, f in flows.items():
        if f["group"] is not None and f["status"] == "committed":
            k = (f["parent"], f["group"])
            winners[k] = winners.get(k, 0) + 1
            if winners[k] > 1:
                bad.append(("two_speculative_winners", fid))
    return bad


def upgrade(v1):
    """Convert a v1 tree document (one JSON state with a global counter) to v2 flows."""
    flows = deepcopy(v1["flows"])
    state = {"flows": flows, "effects": deepcopy(v1["effects"]), "size": len(flows)}
    order = []
    for fid, f in flows.items():
        if f["parent"] is None:
            order = _subtree(state, fid)
    for fid in order:
        f = flows[fid]
        f["path"] = [] if f["parent"] is None else [*flows[f["parent"]]["path"], f["parent"]]
        f["depth"] = len(f["path"])
        f["seq"] = v1["seq"]  # later receipts of every flow stay above every v1 receipt
    for fid in reversed(order):
        f = flows[fid]
        kids = [flows[c] for c in f["children"]]
        f["held"] = _consumed_by_definition(state, fid) - f["spent"]
        f["live"] = sum(c["status"] in LIVE for c in kids)
        f["groups"] = {}
        for c in kids:
            if c["group"] is not None:
                f["groups"].setdefault(c["group"], []).append(c["id"])
        f["decided"] = sorted(
            {c["group"] for c in kids if c["group"] and c["status"] == "committed"}
        )
    return state
