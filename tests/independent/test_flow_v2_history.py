"""Concurrent PostgreSQL histories compared with the full-tree sequential kernel."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from random import Random
from threading import Barrier
from time import perf_counter_ns
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from backend.engines import flow as kernel
from tests.independent.flow_v2_history import Event, linearization


def test_search_rejects_impossible_history():
    # Two increments both reporting the same post-increment counter cannot be serialized.
    def transition(state, event):
        state["count"] += 1
        return 200, {"count": state["count"]}

    events = [Event(0, 3, "a", {}, 200, {"count": 1}), Event(1, 2, "b", {}, 200, {"count": 1})]
    assert linearization({"count": 0}, events, transition, lambda s: True)[0] is None
    # These responses could fit overlapping operations, but not their recorded order.
    events = [Event(0, 1, "a", {}, 200, {"count": 2}), Event(2, 3, "b", {}, 200, {"count": 1})]
    assert linearization({"count": 0}, events, transition, lambda s: True)[0] is None


@pytest.mark.parametrize("workers", [8, 16, 32])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_postgresql_mixed_history_is_linearizable(db, workers, seed):
    from backend.core import issue
    from backend.main import app
    from backend.modules import flow

    org = uuid4().hex
    identities = {
        name: issue(org, role, ["sync"])
        for name, role in (
            ("a", "manager"),
            ("b", "agent"),
            ("c", "agent"),
        )
    }
    expires = datetime.now(UTC) + timedelta(minutes=10)
    now = flow.us(datetime.now(UTC))
    initial = kernel.empty()
    root_spec = {
        "request_id": "history",
        "flow": "root",
        "rights": ["w"],
        "budget": 80,
        "deadline": expires.isoformat(),
    }
    kernel.create(initial, "root", identities["a"][0], ["w"], 80, flow.us(expires), now)
    parse = TypeAdapter(flow.Operation)

    def snapshot(state):
        return {
            "flows": {fid: kernel.view(state, fid) for fid in state["flows"]},
            "effects": len(state["effects"]),
            "seq": sum(f["seq"] for f in state["flows"].values()),
        }

    def transition(state, event):
        if event.request is None:
            return 200, snapshot(state)
        try:
            got = flow.call(parse.validate_python(event.request), state, event.actor, now)
        except HTTPException as error:
            return error.status_code, {"detail": error.detail}
        assert not kernel.check(state)
        return 200, got

    def spawn(parent, child, holder, budget=10, group=None):
        return {
            "op": "spawn",
            "parent": parent,
            "child": child,
            "epoch": 1,
            "rights": ["w"],
            "budget": budget,
            "holder": identities[holder][0],
            "group": group,
        }

    def effect(fid, key, cost=7):
        return {
            "op": "effect",
            "flow": fid,
            "epoch": 1,
            "key": key,
            "right": "w",
            "cost": cost,
            "payload_sha256": "a" * 64,
        }

    with TestClient(app) as client:

        def request(name, method, path, body=None):
            response = client.request(
                method,
                "/v1/sync/flows" + path,
                json=body,
                headers={"X-API-Key": identities[name][1]},
            )
            return response.status_code, response.json()

        code, result = request("a", "POST", "", root_spec)
        assert code == 200, result
        tree = result["tree"]

        def setup(name, body):
            code, result = request(name, "POST", f"/{tree}/ops", body)
            assert code == 200, result
            expected = transition(initial, Event(0, 0, identities[name][0], body, code, result))
            assert expected == (code, result)
            return result

        for fid in ("x", "y", "z", "s"):
            setup("a", spawn("root", fid, "b", group="race" if fid in ("x", "y") else None))
        sealed = setup(
            "b",
            {
                "op": "suspend",
                "flow": "s",
                "epoch": 1,
                "state_sha256": "b" * 64,
                "heirs": [identities["b"][0], identities["c"][0]],
            },
        )
        resume = {
            "op": "resume",
            "flow": "s",
            "epoch": 2,
            "continuation_sha256": sealed["continuation_sha256"],
        }
        code, view = request("a", "GET", f"/{tree}")
        assert code == 200 and view == {"tree": tree, **snapshot(initial)}

        moves = [
            ("b", effect("x", "once")),
            ("b", {"op": "commit", "flow": "x", "epoch": 1, "result_sha256": "c" * 64}),
            ("a", {"op": "cancel", "flow": "y", "via": "root", "epoch": 1}),
            ("a", spawn("root", "new", "b")),
            ("b", {"op": "suspend", "flow": "z", "epoch": 1, "state_sha256": "d" * 64}),
            ("a", {"op": "preempt", "flow": "z", "via": "root", "epoch": 1}),
            ("b", resume),
            ("c", resume),
        ]
        if workers >= 16:
            moves += [
                ("a", {"op": "revoke", "flow": "x", "via": "root", "epoch": 1, "rights": ["w"]}),
                ("b", effect("x", "once")),
                ("b", effect("y", "once")),
                ("b", spawn("x", "child", "b", budget=2)),
                ("b", effect("new", "new-effect")),
                ("b", effect("z", "z-effect")),
                ("b", {"op": "commit", "flow": "y", "epoch": 1, "result_sha256": "e" * 64}),
                ("a", None),
            ]
        if workers == 32:
            # Retain the sixteen mixed operations and add contention on an
            # existing receipt without twelve further mutable-state branches.
            replay = effect("root", "recorded-before-wave", cost=1)
            setup("a", replay)
            moves += [("a", replay) for _ in range(12)]
            moves += [
                ("a", None),
                ("b", None),
                ("a", spawn("root", "more", "c")),
                ("a", {"op": "cancel", "flow": "z", "via": "root", "epoch": 1}),
            ]
        Random(seed * 100 + workers).shuffle(moves)
        barrier = Barrier(workers)

        def record(move):
            name, body = move
            barrier.wait(timeout=30)
            start = perf_counter_ns()
            if body is None:
                status, response = request(name, "GET", f"/{tree}")
                if status == 200:
                    response = {k: v for k, v in response.items() if k != "tree"}
            else:
                status, response = request(name, "POST", f"/{tree}/ops", body)
            end = perf_counter_ns()
            return Event(start, end, identities[name][0], body, status, response)

        with ThreadPoolExecutor(workers) as pool:
            events = list(pool.map(record, moves))
        assert datetime.now(UTC) < expires
        code, observed = request("a", "GET", f"/{tree}")
        assert code == 200, observed
        witness, visits = linearization(
            initial,
            events,
            transition,
            lambda state: observed == {"tree": tree, **snapshot(state)},
            limit=5_000,
        )
        assert witness is not None, (visits, events, observed)
        print(f"Flow history: {workers} concurrent calls, {visits} search visits")
