"""Bounded comparison of literal reservation-to-Flow mapping, including counterexamples."""

import json
from collections import deque
from copy import deepcopy
from dataclasses import dataclass, replace

import pytest

from backend.engines import flow
from tests.api.test_flow_api import call, deadline, keys  # noqa: F401
from tests.api.test_sync_team import team  # noqa: F401


@dataclass(frozen=True)
class Lease:
    owner: str | None = None
    epoch: int = 0
    expires: int = 0

    def visible(self, now):
        return (self.owner, self.epoch, self.expires) if self.expires > now else None


def sync_step(lease, action, actor, epoch, now):
    """Independent specification of a single Sync lease. Transfer projects one cycle leg."""
    live = lease.visible(now) is not None
    if action == "reserve":
        if live and (lease.owner != actor or lease.epoch != epoch):
            return None
        if not live and epoch is not None:
            return None
        return Lease(actor, lease.epoch + 1, now + 3)
    if action == "release" and live and (lease.owner, lease.epoch) == (actor, epoch):
        return replace(lease, expires=0)
    if action == "transfer" and live and actor != lease.owner and epoch == lease.epoch:
        return replace(lease, owner=actor, epoch=lease.epoch + 1)
    return None


def literal_flow_step(state, action, actor, epoch, now):
    """Implement the proposed correspondence using public sequential kernel operations."""
    candidate = deepcopy(state)
    try:
        node = candidate["flows"].get("path")
        if action == "reserve":
            if epoch is not None:
                flow.renew(candidate, "path", actor, epoch, now)
            elif node is not None and node["status"] == "running":
                receipt = flow.reclaim(candidate, "path", actor, now)
                flow.resume(
                    candidate,
                    "path",
                    actor,
                    receipt["epoch"],
                    now,
                    continuation_sha256=receipt["continuation_sha256"],
                )
            else:
                flow.spawn(
                    candidate,
                    "root",
                    "path",
                    "manager",
                    1,
                    now,
                    rights=["write"],
                    budget=1,
                    holder=actor,
                    lease_us=3,
                    standby=["b" if actor == "a" else "a"],
                )
        elif action == "release":
            flow.commit(candidate, "path", actor, epoch, now, result_sha256="a" * 64)
        elif action == "transfer":
            # One leg of the proposed atomic transfer: suspend by the old holder,
            # resume by the explicitly named new holder.
            if node is None or actor == node["holder"]:
                return None
            receipt = flow.suspend(
                candidate,
                "path",
                node["holder"],
                epoch,
                now,
                state_sha256="b" * 64,
                obligations=[],
                heirs=[actor],
            )
            flow.resume(
                candidate,
                "path",
                actor,
                receipt["epoch"],
                now,
                continuation_sha256=receipt["continuation_sha256"],
            )
        return candidate
    except flow.KernelError:
        return None


def visible_flow(state, now):
    node = state["flows"].get("path")
    if node and node["status"] == "running" and node["lease_until"] > now:
        return node["holder"], node["epoch"], node["lease_until"]
    return None


def test_literal_refinement_has_observable_counterexamples():
    initial = flow.empty()
    flow.create(initial, "root", "manager", ["write"], 1, 100, 0)
    queue = deque([(Lease(), initial, 0, ())])
    visited = set()
    examples = {}
    while queue:
        lease, state, now, trace = queue.popleft()
        key = lease, json.dumps(state, sort_keys=True), now
        if key in visited or len(trace) == 5:
            continue
        visited.add(key)
        for action in ("reserve", "release", "transfer", "tick"):
            if action == "tick":
                queue.append((lease, state, now + 3, (*trace, (action,))))
                continue
            for actor in ("a", "b", "c"):
                for epoch in (None, lease.epoch, max(0, lease.epoch - 1)):
                    # The adapters receive valid API-shaped commands only.
                    if action != "reserve" and not epoch:
                        continue
                    step = (action, actor, epoch)
                    sync_next = sync_step(lease, *step, now)
                    flow_next = literal_flow_step(state, *step, now)
                    if sync_next is None:
                        if flow_next is not None:
                            examples.setdefault("flow_accepts_sync_rejects", (*trace, step))
                        continue
                    if flow_next is None or sync_next.visible(now) != visible_flow(flow_next, now):
                        if action == "reserve":
                            kind = (
                                "renew"
                                if epoch is not None
                                else "reacquire"
                                if lease.expires == 0
                                else "expired_takeover"
                            )
                        else:
                            kind = action
                        examples.setdefault(kind, (*trace, step))
                    else:
                        queue.append((sync_next, flow_next, now, (*trace, step)))
    assert {"renew", "reacquire", "expired_takeover", "transfer"} <= examples.keys()
    assert len(examples["renew"]) == 2
    print(
        f"Literal Sync/Flow mapping: {len(visited)} matching product states, counterexamples {examples}"
    )


def test_postgresql_sync_and_flow_renewal_have_different_epochs(team, keys):  # noqa: F811
    ws = team.ws
    assert (
        team("a", "reserve", workspace=ws, resources=["sample"], lease_seconds=60)["held"][0][
            "epoch"
        ]
        == 1
    )
    assert (
        team(
            "a",
            "reserve",
            workspace=ws,
            resources=["sample"],
            lease_seconds=60,
            epochs={"sample": 1},
        )["held"][0]["epoch"]
        == 2
    )
    team("a", "release", workspace=ws, resources=["sample"], epochs={"sample": 1}, code=409)

    client, k = keys
    result, root = call(
        client,
        k["A"],
        "POST",
        "",
        {
            "request_id": "refine",
            "flow": "root",
            "rights": ["w"],
            "budget": 10,
            "deadline": deadline(),
        },
    )
    assert result == 200, root
    path = f"/{root['tree']}/ops"
    result, child = call(
        client,
        k["A"],
        "POST",
        path,
        {
            "op": "spawn",
            "parent": "root",
            "child": "sample",
            "epoch": 1,
            "rights": ["w"],
            "budget": 1,
            "holder": k["B"][0],
            "lease_us": 60_000_000,
            "standby": [k["C"][0]],
        },
    )
    assert result == 200 and child["epoch"] == 1
    result, renewal = call(
        client, k["B"], "POST", path, {"op": "renew", "flow": "sample", "epoch": 1}
    )
    assert result == 200 and renewal["epoch"] == 1
    result, commit = call(
        client,
        k["B"],
        "POST",
        path,
        {"op": "commit", "flow": "sample", "epoch": 1, "result_sha256": "a" * 64},
    )
    assert result == 200, commit


def test_generation_per_acquisition_still_has_finite_capacity():
    # A parent per resource and a new unique child per acquisition avoids reusing
    # closed flows, but closed children still count against the tree's size cap.
    state = flow.empty()
    flow.create(state, "root", "manager", ["write"], 1, 100, 0)
    lease = Lease()
    for generation in range(1, flow.MAX_FLOWS):
        lease = sync_step(lease, "reserve", "a", None, 0)
        flow.spawn(
            state,
            "root",
            f"gen-{generation}",
            "manager",
            1,
            0,
            rights=["write"],
            budget=1,
            holder="a",
            lease_us=3,
            standby=["b"],
        )
        lease = sync_step(lease, "release", "a", lease.epoch, 0)
        flow.commit(state, f"gen-{generation}", "a", 1, 0, result_sha256="a" * 64)
    assert sync_step(lease, "reserve", "a", None, 0).epoch == flow.MAX_FLOWS
    with pytest.raises(flow.KernelError, match="tree_full"):
        flow.spawn(
            state,
            "root",
            "next",
            "manager",
            1,
            0,
            rights=["write"],
            budget=1,
            holder="a",
            lease_us=3,
            standby=["b"],
        )
