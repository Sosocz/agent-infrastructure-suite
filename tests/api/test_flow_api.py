"""Flow Kernel on PostgreSQL: authenticated holders, fencing, exactly-one resumer, isolation."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def keys(db):
    from backend.core import issue
    from backend.main import app

    org = uuid4().hex
    with TestClient(app) as client:
        made = {
            name: issue(org, role, ["sync"])
            for name, role in (("A", "manager"), ("B", "agent"), ("C", "agent"), ("R", "reader"))
        }
        made["X"] = issue(uuid4().hex, "manager", ["sync"])
        made["org"] = org
        yield client, made


def call(client, key, method, path, body=None):
    r = client.request(method, "/v1/sync/flows" + path, json=body, headers={"X-API-Key": key[1]})
    return r.status_code, r.json()


def deadline(minutes=10):
    return (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat()


def test_cross_model_handover_with_fencing(keys):
    client, k = keys
    s, t = call(
        client,
        k["A"],
        "POST",
        "",
        {
            "request_id": "mission",
            "flow": "root",
            "rights": ["read", "write"],
            "budget": 1000,
            "deadline": deadline(),
            "model": "model-a",
        },
    )
    assert s == 200, t
    tree = t["tree"]
    op = lambda key, body: call(client, key, "POST", f"/{tree}/ops", body)
    s, r = op(
        k["A"],
        {
            "op": "spawn",
            "parent": "root",
            "child": "edit",
            "epoch": 1,
            "rights": ["write"],
            "budget": 100,
            "holder": k["B"][0],
            "model": "model-b",
        },
    )
    assert s == 200, r
    assert (
        op(
            k["B"],
            {
                "op": "effect",
                "flow": "edit",
                "epoch": 1,
                "key": "e1",
                "right": "write",
                "cost": 10,
                "payload_sha256": "a" * 64,
            },
        )[0]
        == 200
    )
    # The acting identity is the authenticated key: A cannot act as B's holder of "edit".
    assert op(
        k["A"],
        {
            "op": "effect",
            "flow": "edit",
            "epoch": 1,
            "key": "e2",
            "right": "write",
            "cost": 1,
            "payload_sha256": "b" * 64,
        },
    ) == (409, {"detail": "stale_epoch"})
    # No request field can name the actor.
    assert (
        op(
            k["A"],
            {
                "op": "effect",
                "flow": "edit",
                "epoch": 1,
                "key": "e2",
                "right": "write",
                "cost": 1,
                "payload_sha256": "b" * 64,
                "actor": k["B"][0],
            },
        )[0]
        == 422
    )
    # B goes silent; A preempts; B's epoch 1 is fenced from now on.
    s, pre = op(
        k["A"],
        {
            "op": "preempt",
            "flow": "edit",
            "via": "root",
            "epoch": 1,
            "heirs": [k["B"][0], k["C"][0]],
        },
    )
    assert s == 200, pre
    assert (
        op(
            k["B"],
            {
                "op": "effect",
                "flow": "edit",
                "epoch": 1,
                "key": "e3",
                "right": "write",
                "cost": 1,
                "payload_sha256": "c" * 64,
            },
        )[0]
        == 409
    )

    # B and C race to resume the same sealed continuation: exactly one wins.
    body = {
        "op": "resume",
        "flow": "edit",
        "epoch": pre["epoch"],
        "continuation_sha256": pre["continuation_sha256"],
        "model": "model-c",
    }
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda key: op(key, body), [k["B"], k["C"]]))
    assert sorted(s for s, _ in results) == [200, 409], results
    winner = k["B"] if results[0][0] == 200 else k["C"]
    epoch = next(r for s, r in results if s == 200)["epoch"]
    assert (
        op(
            winner,
            {
                "op": "effect",
                "flow": "edit",
                "epoch": epoch,
                "key": "e4",
                "right": "write",
                "cost": 5,
                "payload_sha256": "d" * 64,
            },
        )[0]
        == 200
    )
    s, view = call(client, k["R"], "GET", f"/{tree}")
    assert s == 200
    edit = view["flows"]["edit"]
    assert edit["spent"] == 15 and edit["epoch"] == epoch
    assert [x["model"] for x in edit["lineage"]] == ["model-b", "model-c"]
    assert view["flows"]["root"]["available"] == 900


def test_effect_retry_is_exactly_once_and_budget_conserved(keys):
    client, k = keys
    _, t = call(
        client,
        k["A"],
        "POST",
        "",
        {
            "request_id": "m2",
            "flow": "root",
            "rights": ["pay"],
            "budget": 50,
            "deadline": deadline(),
        },
    )
    tree = t["tree"]
    body = {
        "op": "effect",
        "flow": "root",
        "epoch": 1,
        "key": "invoice-7",
        "right": "pay",
        "cost": 30,
        "payload_sha256": "a" * 64,
    }
    with ThreadPoolExecutor(4) as pool:
        results = list(
            pool.map(lambda _: call(client, k["A"], "POST", f"/{tree}/ops", body), range(4))
        )
    assert all(s == 200 for s, _ in results) and len({r["seq"] for _, r in results}) == 1
    assert call(client, k["A"], "POST", f"/{tree}/ops", body | {"key": "invoice-8"}) == (
        409,
        {"detail": "budget_exceeded"},
    )
    _, view = call(client, k["A"], "GET", f"/{tree}")
    assert view["flows"]["root"]["spent"] == 30 and view["effects"] == 1


def test_isolation_and_eligibility(keys):
    client, k = keys
    _, t = call(
        client,
        k["A"],
        "POST",
        "",
        {"request_id": "m3", "flow": "root", "rights": ["r"], "budget": 5, "deadline": deadline()},
    )
    tree = t["tree"]
    assert call(client, k["X"], "GET", f"/{tree}")[0] == 404
    assert (
        call(
            client,
            k["X"],
            "POST",
            f"/{tree}/ops",
            {"op": "cancel", "flow": "root", "via": "root", "epoch": 1},
        )[0]
        == 404
    )
    # A key of another organization cannot be made holder.
    s, r = call(
        client,
        k["A"],
        "POST",
        f"/{tree}/ops",
        {
            "op": "spawn",
            "parent": "root",
            "child": "c",
            "epoch": 1,
            "rights": ["r"],
            "budget": 1,
            "holder": k["X"][0],
        },
    )
    assert (s, r) == (422, {"detail": "holder_not_eligible"})
    # A reader observes but never acts.
    assert (
        call(
            client,
            k["R"],
            "POST",
            f"/{tree}/ops",
            {"op": "cancel", "flow": "root", "via": "root", "epoch": 1},
        )[0]
        == 403
    )


def test_lease_on_server_clock_recovers_a_silent_holder(keys):
    import time

    client, k = keys
    _, t = call(
        client,
        k["A"],
        "POST",
        "",
        {"request_id": "m4", "flow": "root", "rights": ["w"], "budget": 10, "deadline": deadline()},
    )
    tree = t["tree"]

    def op(key, body):
        return call(client, key, "POST", f"/{tree}/ops", body)

    s, r = op(
        k["A"],
        {
            "op": "spawn",
            "parent": "root",
            "child": "job",
            "epoch": 1,
            "rights": ["w"],
            "budget": 5,
            "holder": k["B"][0],
            "lease_us": 3_000_000,
            "standby": [k["C"][0]],
        },
    )
    assert s == 200, r
    assert op(k["C"], {"op": "reclaim", "flow": "job"}) == (409, {"detail": "lease_active"})
    assert op(k["A"], {"op": "reclaim", "flow": "job"}) == (403, {"detail": "not_standby"})
    time.sleep(3.2)  # B never renews (3 s lease: robust to slow requests under load)
    s, sealed = op(k["C"], {"op": "reclaim", "flow": "job"})
    assert s == 200, sealed
    assert op(k["B"], {"op": "renew", "flow": "job", "epoch": 1})[0] == 409
    s, got = op(
        k["C"],
        {
            "op": "resume",
            "flow": "job",
            "epoch": sealed["epoch"],
            "continuation_sha256": sealed["continuation_sha256"],
        },
    )
    assert s == 200, got
    assert op(k["C"], {"op": "renew", "flow": "job", "epoch": got["epoch"]})[0] == 200


def root(client, k, name, budget=1000):
    s, t = call(
        client,
        k["A"],
        "POST",
        "",
        {
            "request_id": name,
            "flow": "root",
            "rights": ["w"],
            "budget": budget,
            "deadline": deadline(),
        },
    )
    assert s == 200, t
    return t["tree"]


def effect(flow, key, epoch=1, cost=1):
    return {
        "op": "effect",
        "flow": flow,
        "epoch": epoch,
        "key": key,
        "right": "w",
        "cost": cost,
        "payload_sha256": "a" * 64,
    }


def test_v2_effects_on_distinct_flows_run_in_parallel_and_conserve_budget(keys):
    client, k = keys
    tree = root(client, k, "par", budget=1000)
    op = lambda key, body: call(client, key, "POST", f"/{tree}/ops", body)
    for i in range(8):
        s, r = op(
            k["A"],
            {
                "op": "spawn",
                "parent": "root",
                "child": f"w{i}",
                "epoch": 1,
                "rights": ["w"],
                "budget": 30,
                "holder": k["B"][0],
            },
        )
        assert s == 200, r

    def worker(i):
        return [op(k["B"], effect(f"w{i}", f"e{i}-{j}", cost=3))[0] for j in range(12)]

    with ThreadPoolExecutor(8) as pool:
        codes = [c for got in pool.map(worker, range(8)) for c in got]
    # Each flow holds 30: ten effects of 3 pass, the last two are refused on budget.
    assert codes.count(200) == 80 and codes.count(409) == 16, codes
    s, view = call(client, k["A"], "GET", f"/{tree}")
    assert s == 200 and view["effects"] == 80
    assert all(view["flows"][f"w{i}"]["spent"] == 30 for i in range(8))
    assert view["flows"]["root"]["available"] == 1000 - 8 * 30


def test_v2_same_effect_key_on_two_flows_counts_once(keys):
    client, k = keys
    tree = root(client, k, "dup")
    op = lambda key, body: call(client, key, "POST", f"/{tree}/ops", body)
    for name in ("a", "b"):
        assert (
            op(
                k["A"],
                {
                    "op": "spawn",
                    "parent": "root",
                    "child": name,
                    "epoch": 1,
                    "rights": ["w"],
                    "budget": 10,
                    "holder": k["B"][0],
                },
            )[0]
            == 200
        )
    with ThreadPoolExecutor(2) as pool:
        got = list(pool.map(lambda f: op(k["B"], effect(f, "same")), ("a", "b")))
    assert sorted(s for s, _ in got) == [200, 409], got
    _s, view = call(client, k["A"], "GET", f"/{tree}")
    assert view["effects"] == 1
    assert view["flows"]["a"]["spent"] + view["flows"]["b"]["spent"] == 1


def test_v2_concurrent_cascades_never_deadlock_or_overdraw(keys):
    client, k = keys
    tree = root(client, k, "mix", budget=10_000)
    op = lambda key, body: call(client, key, "POST", f"/{tree}/ops", body)
    for i in range(4):
        assert (
            op(
                k["A"],
                {
                    "op": "spawn",
                    "parent": "root",
                    "child": f"m{i}",
                    "epoch": 1,
                    "rights": ["w"],
                    "budget": 1000,
                    "holder": k["B"][0],
                    "group": "race",
                },
            )[0]
            == 200
        )
        for j in range(3):
            assert (
                op(
                    k["B"],
                    {
                        "op": "spawn",
                        "parent": f"m{i}",
                        "child": f"m{i}.{j}",
                        "epoch": 1,
                        "rights": ["w"],
                        "budget": 100,
                    },
                )[0]
                == 200
            )
    moves = []
    for i in range(4):
        for j in range(3):
            moves += [(k["B"], effect(f"m{i}.{j}", f"x{i}{j}{n}", cost=7)) for n in range(4)]
            moves.append(
                (
                    k["B"],
                    {"op": "commit", "flow": f"m{i}.{j}", "epoch": 1, "result_sha256": "c" * 64},
                )
            )
        moves.append(
            (k["B"], {"op": "commit", "flow": f"m{i}", "epoch": 1, "result_sha256": "c" * 64})
        )
        moves.append(
            (
                k["A"],
                {"op": "revoke", "flow": f"m{i}", "via": "root", "epoch": 1, "rights": ["nothing"]},
            )
        )
    moves.append((k["A"], {"op": "cancel", "flow": "m3", "via": "root", "epoch": 1}))
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda m: op(*m)[0], moves))
    assert 500 not in codes and set(codes) <= {200, 403, 409}, codes
    _s, view = call(client, k["A"], "GET", f"/{tree}")
    flows = view["flows"]
    assert (
        sum(f["status"] == "committed" for n, f in flows.items() if "." not in n and n != "root")
        <= 1
    )
    for name, f in flows.items():
        assert f["available"] >= 0 or f["status"] in ("committed", "cancelled"), (name, f)
        if f["status"] in ("committed", "cancelled"):
            assert all(flows[c]["status"] in ("committed", "cancelled") for c in f["children"])
    spent = sum(f["spent"] for f in flows.values())
    assert spent == 7 * view["effects"] and flows["root"]["available"] >= 10_000 - 4 * 1000


def test_t78_tree_is_converted_on_first_use(keys):
    import json
    from pathlib import Path

    from sqlalchemy import text

    from backend.core import engine
    from backend.modules import flow
    from backend.modules.certification import digest

    client, k = keys
    # The T78 engine stored one document per tree: reuse the v1 fixture of the kernel tests.
    source = Path(__file__).parents[1] / "test_flow_kernel.py"
    raw = source.read_text(encoding="utf-8").split('V1_TREE = json.loads(\n    """')[1]
    v1 = json.loads(raw.split('"""')[0])
    for name in ("A", "B", "C"):
        v1 = json.loads(json.dumps(v1).replace(f'"{name}"', f'"{k[name][0]}"'))
    for f in v1["flows"].values():
        f["deadline_us"] = 4 * 10**15  # year 2096, in microseconds
    tree = digest([flow.LEGACY, k["org"], k["A"][0], "t78"])
    plan = {
        "request_id": "t78",
        "flow": "r",
        "rights": ["read", "write"],
        "budget": 100,
        "deadline": "2030-01-01T00:00:00Z",
        "model": None,
    }
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :o, true)"), {"o": k["org"]})
        conn.execute(
            text("INSERT INTO resources(org,kind,id,body) VALUES (:o,:k,:i,cast(:b AS jsonb))"),
            {
                "o": k["org"],
                "k": flow.LEGACY,
                "i": tree,
                "b": json.dumps({"plan": plan, "root": "r", "state": v1}),
            },
        )
    s, view = call(client, k["R"], "GET", f"/{tree}")
    assert s == 200, view
    assert view["effects"] == 3 and view["flows"]["r"]["available"] == 80
    sealed = view["flows"]["w"]["continuation_sha256"]
    s, got = call(
        client,
        k["C"],
        "POST",
        f"/{tree}/ops",
        {"op": "resume", "flow": "w", "epoch": 2, "continuation_sha256": sealed},
    )
    assert s == 200 and got["seq"] > 8, got
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :o, true)"), {"o": k["org"]})
        left = conn.execute(
            text("SELECT body FROM resources WHERE org=:o AND kind=:k AND id=:i"),
            {"o": k["org"], "k": flow.LEGACY, "i": tree},
        ).scalar_one()
    # Compacted, never deleted: the runtime role holds no DELETE grant.
    assert left == {"plan": plan, "root": "r", "migrated": flow.HEAD}


def test_private_checkpoint_handoff(keys):
    from base64 import b64encode
    from hashlib import sha256

    client, k = keys
    payload = b"private continuation\0"
    encoded = b64encode(payload).decode("ascii")
    digest = sha256(payload).hexdigest()
    code, root = call(
        client,
        k["A"],
        "POST",
        "",
        {
            "request_id": "checkpoint",
            "flow": "root",
            "rights": ["read"],
            "budget": 3,
            "deadline": deadline(),
        },
    )
    assert code == 200
    tree = root["tree"]

    def op(key, **body):
        return call(client, k[key], "POST", f"/{tree}/ops", {"flow": "root", **body})

    spec = {"op": "suspend", "epoch": 1, "state_sha256": digest, "heirs": [k["B"][0]]}
    for bad in ("?", "ZXhhbXBsZQ=="):
        assert op("A", **spec, checkpoint_b64=bad)[0] == 422
    code, sealed = op("A", **spec, checkpoint_b64=encoded)
    assert code == 200
    assert encoded not in str(call(client, k["R"], "GET", f"/{tree}"))
    resume = {
        "op": "resume",
        "epoch": sealed["epoch"],
        "continuation_sha256": sealed["continuation_sha256"],
    }
    assert op("C", **resume)[0] == 403
    code, resumed = op("B", **resume)
    assert code == 200
    read = {"op": "read_checkpoint", "epoch": resumed["epoch"]}
    assert op("A", **read)[0] == 409
    assert op("B", **read) == (200, {"checkpoint_b64": encoded, "state_sha256": digest})
    assert op("B", **read)[0] == 200
    code, second = op(
        "B", op="suspend", epoch=resumed["epoch"], state_sha256=digest, heirs=[k["C"][0]]
    )
    assert code == 200
    code, next_holder = op(
        "C", op="resume", epoch=second["epoch"], continuation_sha256=second["continuation_sha256"]
    )
    assert code == 200
    assert op("C", op="read_checkpoint", epoch=next_holder["epoch"])[0] == 404
