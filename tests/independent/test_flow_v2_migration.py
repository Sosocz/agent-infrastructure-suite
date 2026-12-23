"""Concurrent T78 migration preserves the original effect receipts on PostgreSQL."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from sqlalchemy import text

from tests.api.test_flow_api import call, keys  # noqa:F401
from tests.test_flow_kernel import V1_TREE


def test_concurrent_first_use_of_t78_tree(keys, db):  # noqa:F811
    from backend.modules import flow
    from backend.modules.certification import digest

    client, k = keys
    state = json.dumps(V1_TREE)
    for name in ("A", "B", "C"):
        state = state.replace(f'"{name}"', f'"{k[name][0]}"')
    state = json.loads(state)
    for node in state["flows"].values():
        node["deadline_us"] = 4 * 10**15
    tree = digest([flow.LEGACY, k["org"], k["A"][0], "concurrent-migration"])
    plan = {
        "request_id": "concurrent-migration",
        "flow": "r",
        "rights": ["read", "write"],
        "budget": 100,
        "deadline": "2096-10-02T07:06:40Z",
        "model": None,
    }
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :o, true)"), {"o": k["org"]})
        conn.execute(
            text("INSERT INTO resources(org,kind,id,body) VALUES (:o,:k,:i,cast(:b AS jsonb))"),
            {
                "o": k["org"],
                "k": flow.LEGACY,
                "i": tree,
                "b": json.dumps({"plan": plan, "root": "r", "state": state}),
            },
        )
    old = state["effects"]["e"]
    retry = {
        "op": "effect",
        "flow": "w",
        "epoch": old["epoch"],
        "key": "e",
        "right": old["right"],
        "cost": old["cost"],
        "payload_sha256": old["payload_sha256"],
    }
    barrier = Barrier(16)

    def invoke(i):
        barrier.wait(timeout=30)
        if i < 7:
            code, view = call(client, k["R"], "GET", f"/{tree}")
            assert code == 200 and view["effects"] == 3
            assert len(view["flows"]) in (4, 5)
        elif i < 15:
            code, response = call(client, k["B"], "POST", f"/{tree}/ops", retry)
            assert (code, response) == (200, old | {"replayed": True})
        else:
            code, response = call(
                client,
                k["A"],
                "POST",
                f"/{tree}/ops",
                {
                    "op": "spawn",
                    "parent": "r",
                    "child": "additional",
                    "epoch": 1,
                    "rights": ["read"],
                    "budget": 1,
                },
            )
            assert code == 200, response

    with ThreadPoolExecutor(16) as pool:
        list(pool.map(invoke, range(16)))
    code, view = call(client, k["A"], "GET", f"/{tree}")
    assert code == 200 and view["effects"] == 3 and len(view["flows"]) == 5
    assert view["flows"]["r"]["available"] == 79
    assert view["flows"]["w"]["spent"] == 2
    # The known legacy effect remains replayable after conversion and after a new operation.
    assert call(client, k["B"], "POST", f"/{tree}/ops", retry) == (200, old | {"replayed": True})
