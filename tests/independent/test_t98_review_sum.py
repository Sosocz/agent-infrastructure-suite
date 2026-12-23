"""Review of lot T98: hostile participants of a secure sum, and an oracle for fair attention."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from random import Random

import httpx
import pytest
from ais_client import APIError
from ais_client import secure_sum as sdk
from ais_client.secure_sum import SecureSum

from backend.engines import secure_sum as host
from tests.api.test_secure_sum_api import person, spec, world  # noqa: F401
from tests.independent.test_secure_sum import terms


def test_a_confirmation_the_peers_will_refuse_is_refused_by_the_host():
    # 1.0 == 1 in Python, but the signature covers the text "1.0": every honest peer then stops.
    _, doc = terms(4, 3, 1)
    sets = {step: [1, 2, 3, 4] for step in ("keys", "shares", "masked")}
    good = {"shared": [1, 2, 3, 4], "masked": [1, 2, 3, 4]}
    host.check_payload(doc, sets, "confirm", 1, good)
    for first in (1.0, True):
        with pytest.raises(host.Refused):
            host.check_payload(doc, sets, "confirm", 1, good | {"masked": [first, 2, 3, 4]})


def test_a_low_order_key_does_not_consume_the_budget_of_honest_participants(tmp_path):
    ids, doc = terms(4, 3, 1)
    plan = host.read_terms(doc)
    people = {
        i: sdk.Participant(
            k,
            doc,
            {"x": 1, "y": 1},
            trusted=set(doc["participants"]),
            journal=sdk.Journal(tmp_path / str(i), 10**7),
            sensitivity_squared=1,
        )
        for i, k in enumerate(ids, 1)
    }
    sent = {i: p.answer("keys", {}) for i, p in people.items()}
    payload = sent[4]["payload"] | {"s": "00" * 32}
    signature = ids[3].sign(host.signed(plan, "keys", 4, payload)).hex()
    sent[4] = {"payload": payload, "signature": signature}
    people[4]._public = payload
    with pytest.raises(sdk.Refused):
        shares = {i: p.answer("shares", {"keys": sent}) for i, p in people.items()}
        inbox = {str(i): shares[i]["payload"]["to"]["1"] for i in (2, 3, 4)}
        people[1].answer("masked", {"shares": inbox})
    assert people[1].journal.spent() == {}


@pytest.mark.parametrize("value", ['"\\ud800"', "NaN", "1e999", "[" * 900 + "]" * 900])
def test_an_unsigned_message_never_causes_a_server_error(world, value):  # noqa: F811
    clients, dataset, keys = world
    rid = SecureSum(clients["manager"], dataset).open(spec(keys))["id"]
    body = '{"step":"keys","sender":1,"payload":{"c":VALUE},"signature":"SIGNATURE"}'
    body = body.replace("VALUE", value).replace("SIGNATURE", "0" * 128)
    agent = clients["agent"]
    with pytest.raises(APIError) as error:
        agent._call("POST", f"datasets/{dataset}/secure-sums/{rid}/messages", RawJson(body))
    assert error.value.status == 422


class RawJson(dict):
    def __init__(self, text):
        self.text = text


@pytest.fixture(autouse=True)
def raw_json(monkeypatch):
    """Send exact text when the body is a RawJson: the SDK cannot write invalid JSON."""
    build = httpx.Client.build_request

    def patched(self, method, url, **kw):
        if isinstance(kw.get("json"), RawJson):
            kw["content"] = kw.pop("json").text
            kw["headers"] = {**(kw.get("headers") or {}), "content-type": "application/json"}
        return build(self, method, url, **kw)

    monkeypatch.setattr(httpx.Client, "build_request", patched)


def test_concurrent_rounds_and_closes_neither_overspend_nor_refund_twice(world):  # noqa: F811
    clients, dataset, keys = world
    sums, ledger = SecureSum(clients["manager"], dataset), clients["manager"].datasets

    def attempt(call, *args):
        try:
            return call(*args)
        except APIError as error:
            assert error.status == 409, error
            return None

    with ThreadPoolExecutor(6) as pool:
        work = [pool.submit(attempt, sums.open, spec(keys, f"r{i}")) for i in range(6)]
        opened = [r for r in (w.result() for w in work) if r]
        assert len(opened) == 2
        assert ledger.privacy_budget(dataset)["spent_rho_micro"] == 1_000_000
        rid = opened[0]["id"]
        work = [pool.submit(attempt, sums.close_step, rid, "keys") for _ in range(6)]
        assert sum(w.result() is not None for w in work) == 1
    assert ledger.privacy_budget(dataset)["spent_rho_micro"] == 500_000


def test_fair_wait_stays_under_the_bound_with_irregular_drains_and_backlogged_rivals():
    from backend.modules import attention

    origin = datetime(2026, 1, 1, tzinfo=UTC)
    for seed in range(12):
        rng = Random(seed)
        budget, window = rng.choice([3, 5, 20]), 60
        largest = rng.randint(1, budget - 1)
        gap = int(window * 10**6 * (1 - Fraction(largest, budget)))
        used = rng.sample(range(10), rng.randint(2, 6))
        target, total = used[0], sum(p + 1 for p in used)
        state = {"budget": budget, "interval_seconds": window, "full_us": 0, "lag": {}}
        queue, left, now, count = {}, {}, 0, 0
        for _ in range(150):
            before, now = now, now + (gap if rng.random() < 0.6 else rng.randint(1, gap))
            for p in used:
                for _ in range(6 - sum(q == p for _, q, _ in queue.values())):
                    if p == target and rng.random() < 0.8:
                        continue
                    at, count = rng.randint(before + 1, now), count + 1
                    queue[count] = (at, p, rng.choice([1, largest]))
            rows = [
                {
                    "id": f"{i:06d}",
                    "created_at": origin + timedelta(microseconds=at),
                    "body": {"request": {"priority": p, "cost": cost}},
                }
                for i, (at, p, cost) in queue.items()
            ]
            chosen, _ = attention.fair(state, rows, origin + timedelta(microseconds=now))
            for row in chosen:
                left[int(row["id"])] = (now, *queue[int(row["id"])])
            for i, (done, at, p, cost) in left.items():
                if i in queue:
                    ahead = sum(
                        c
                        for j, (end, a, q, c) in left.items()
                        if q == p and (a, j) < (at, i) and end > at
                    )
                    rest = Fraction((ahead + largest) * (total - p - 1), p + 1)
                    units = rest + (len(used) - 1) * largest + ahead + cost
                    assert done - at <= units * window * 10**6 / budget + gap + 1000
            for row in chosen:
                del queue[int(row["id"])]
