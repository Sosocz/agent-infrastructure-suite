from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import event

from demos.loopback import local_server
from scripts.master_journeys import team, web


@contextmanager
def sql_count(db):
    count = [0]

    def before(*_):
        count[0] += 1

    event.listen(db, "before_cursor_execute", before)
    try:
        yield count
    finally:
        event.remove(db, "before_cursor_execute", before)


def test_web_observation_cache_cost_and_contract(db, tmp_path):
    from backend.core import issue, revoke

    org = uuid4().hex
    mid, manager = issue(org, "manager", ["audit", "coverage", "economics", "contracts"])
    oid, observer = issue(org, "observer", ["audit", "coverage", "economics"])
    try:
        with sql_count(db) as count, local_server() as base:
            result = web(base, manager, oid, observer, tmp_path)
        assert result["contract_valid"] and result["stale_cache_rejected"]
        assert result["external_cost_micros_eur"] == 0
        assert count[0] > result["requests"] > 10
        print(result | {"sql_statements": count[0]})
    finally:
        revoke(oid)
        revoke(mid)


def test_team_exchange_schedule_attention_and_cascade(db, tmp_path):
    from backend.core import issue, revoke

    org = uuid4().hex
    mid, manager = issue(org, "manager", ["sync", "topology"])
    credentials = [issue(org, "agent", ["sync"]) for _ in range(2)]
    agents = [{"id": uid, "key": key} for uid, key in credentials]
    try:
        with sql_count(db) as count, local_server() as base:
            result = team(base, manager, agents, tmp_path)
        assert result["cascade_revocation_enforced"] and result["leases_exchanged"] == 2
        assert result["effects"] == result["attention_delivered"] == 1
        assert count[0] > result["requests"]
        print(result | {"sql_statements": count[0]})
    finally:
        for uid, _ in credentials:
            revoke(uid)
        revoke(mid)
