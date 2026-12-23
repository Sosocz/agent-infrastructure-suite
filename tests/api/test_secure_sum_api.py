"""Secure sum rounds over HTTP: real participants, budget, roles, isolation, erasure."""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from uuid import uuid4

import pytest
from ais_client import APIError, Client, mcp
from ais_client.secure_sum import Journal, Participant, SecureSum
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text


@pytest.fixture
def world(db):
    from backend.core import issue
    from demos.loopback import local_server

    with local_server() as url:
        org, clients = uuid4().hex, {}
        for role in ("manager", "agent", "reader", "observer"):
            clients[role] = Client(url, issue(org, role, ("datasets",))[1])
        clients["foreign"] = Client(url, issue(uuid4().hex, "manager", ("datasets",))[1])
        dataset = clients["manager"]._call(
            "POST",
            "datasets/register",
            {
                "content_b64": b64encode(b"rows").decode(),
                "source": "survey",
                "license": "CC0-1.0",
                "personal_data": True,
            },
        )["id"]
        clients["manager"].datasets.set_privacy_budget(dataset, 1_000_000, "person")
        keys = sorted(
            (Ed25519PrivateKey.generate() for _ in range(4)),
            key=lambda k: k.public_key().public_bytes_raw().hex(),
        )
        yield clients, dataset, keys
        for c in clients.values():
            c.close()


def spec(keys, name="r1", **over):
    return {
        "request_id": name,
        "participants": [k.public_key().public_bytes_raw().hex() for k in keys],
        "threshold": 3,
        "colluders": 1,
        "statistics": ["adults", "minors"],
        "low": 0,
        "high": 100_000,
        "unit": "person",
        "sensitivity_squared": 1,
        "rho_micro": 500_000,
    } | over


def person(tmp_path, keys, i, terms, value):
    return Participant(
        keys[i],
        terms,
        {"adults": value, "minors": 1},
        trusted=set(terms["participants"]),
        journal=Journal(tmp_path / f"{i}.json", 10**7),
        sensitivity_squared=1,
    )


def refused(code, detail, call, *args, **kw):
    with pytest.raises(APIError) as error:
        call(*args, **kw)
    assert error.value.status == code and detail in str(error.value), error.value


def test_a_whole_round_with_one_silent_participant(world, tmp_path, db):
    clients, dataset, keys = world
    host, member = (SecureSum(clients[r], dataset) for r in ("manager", "agent"))
    opened = host.open(spec(keys))
    assert host.open(spec(keys)) == opened and not opened["can_execute"]
    refused(409, "request_id_conflict", host.open, spec(keys, high=5))
    rid, terms = opened["id"], opened["terms"]
    people = [person(tmp_path, keys, i, terms, 1000 * (i + 1)) for i in range(4)]
    silent = people.pop()
    member.send(rid, silent.answer("keys", {}))  # then it disappears
    with ThreadPoolExecutor(3) as pool:
        work = [pool.submit(member.take_part, rid, p, poll=0.05, timeout=60) for p in people]
        limit = monotonic() + 60
        while (state := host.read(rid))["step"] != "shares" or state["answered"] != [1, 2, 3]:
            assert monotonic() < limit
            sleep(0.05)
        host.close_step(rid, "shares")
        done = [w.result() for w in work]
    assert done[0] == done[1] == done[2] and done[0]["status"] == "published", done[0]
    result = done[0]["result"]
    assert result["included"] == [1, 2, 3]
    assert abs(result["statistics"]["adults"] - 6000) < 5 * result["noise"]["half_width_95"]
    assert clients["manager"].datasets.privacy_budget(dataset)["spent_rho_micro"] == 500_000
    refused(409, "step_not_open", host.close_step, rid, "unmask")
    with db.begin() as conn:
        left = conn.execute(
            text("SELECT body FROM resources WHERE kind='secure_sum_message' AND id LIKE :r"),
            {"r": rid + "%"},
        ).scalars()
        assert all(set(body) == {"digest"} for body in left)


def test_budget_is_reserved_and_returned_only_before_unmasking(world):
    clients, dataset, keys = world
    host, ledger = SecureSum(clients["manager"], dataset), clients["manager"].datasets
    first = host.open(spec(keys, "a"))
    host.open(spec(keys, "b"))
    refused(409, "privacy_budget_exhausted", host.open, spec(keys, "c", rho_micro=1))
    refused(409, "privacy_unit_is_fixed", host.open, spec(keys, "d", unit="household"))
    refused(422, "threshold_too_low", host.open, spec(keys, "e", threshold=2))
    failed = host.close_step(first["id"], "keys")
    assert (failed["status"], failed["reason"]) == ("failed", "too_few_participants")
    assert failed["charged_rho_micro"] == 0
    assert ledger.privacy_budget(dataset)["spent_rho_micro"] == 500_000


def test_roles_isolation_and_messages(world, tmp_path):
    clients, dataset, keys = world
    host, member = (SecureSum(clients[r], dataset) for r in ("manager", "agent"))
    refused(403, "role", member.open, spec(keys))
    opened = host.open(spec(keys))
    rid = opened["id"]
    refused(403, "role", member.close_step, rid, "keys")
    refused(404, "", SecureSum(clients["foreign"], dataset).read, rid)
    refused(404, "", SecureSum(clients["foreign"], dataset).inbox, rid, 1)
    refused(403, "role", SecureSum(clients["reader"], dataset).inbox, rid, 1)
    refused(403, "role", clients["agent"].datasets.privacy_budget, dataset)
    one = person(tmp_path, keys, 0, opened["terms"], 5).answer("keys", {})
    assert member.send(rid, one) == member.send(rid, one)
    refused(422, "invalid_signature", member.send, rid, one | {"sender": 2})
    again = person(tmp_path, keys, 0, opened["terms"], 5).answer("keys", {})
    refused(409, "already_answered", member.send, rid, again)
    refused(422, "unknown_sender", member.send, rid, one | {"sender": 9})
    refused(409, "step_not_open", member.send, rid, one | {"step": "masked", "sender": 2})
    state = mcp.call_tool(
        clients["manager"], "ais_secure_sum_status", {"dataset": dataset, "id": rid}
    )
    assert state["structuredContent"]["answered"] == [1]
