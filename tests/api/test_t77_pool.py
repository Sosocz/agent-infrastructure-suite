"""Consented, mutual and revocable pooling of prospective trials between organizations (PG)."""

from uuid import uuid4

import pytest
from ais_client import APIError, Client
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.api.test_sdk_products import Bridge
from tests.api.test_t77_pulse_trial import protocol, report, session

N = 6  # per organization: too few alone, enough pooled over three


@pytest.fixture
def orgs(db):
    from backend.core import issue
    from backend.main import app

    with TestClient(app) as transport:
        made = {}
        for name in "ABCD":
            org = uuid4().hex
            obs_id, obs_key = issue(org, "observer", ["audit"])
            _, man_key = issue(org, "manager", ["audit"])
            made[name] = {
                "org": org,
                "observer_id": obs_id,
                "observer": Client("http://127.0.0.1", obs_key, transport=Bridge(transport)),
                "manager": Client("http://127.0.0.1", man_key, transport=Bridge(transport)),
            }
        yield made
        for o in made.values():
            o["observer"].close()
            o["manager"].close()


def run_trial(o, units=N, **extra):
    """One organization: freeze, two arms, base always fails, candidate always succeeds."""
    m = o["manager"]
    trial = m.pulse.freeze_trial(protocol(units_per_stratum=units, **extra))
    for name, model, ok in (("b", "m1", False), ("c", "m2", True)):
        sid, items = session(m, o["observer_id"], name, model, n=units)
        m.pulse.attach_trial_session(trial["id"], sid)
        report(o["observer"], sid, items, lambda i, ok=ok: ok)
    return trial["id"]


def code(fn, *args, **kw):
    with pytest.raises(APIError) as err:
        fn(*args, **kw)
    return err.value.status, err.value.code


def visible_cells(db, reader, owner):
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :o, true)"), {"o": reader})
        return conn.execute(
            text("SELECT count(*) FROM pulse_pool_cells WHERE org=:o"), {"o": owner}
        ).scalar_one()


def test_mutual_consent_pooling_and_revocation(db, orgs):
    a, b, c, d = (orgs[k] for k in "ABCD")
    ids = {k: run_trial(o) for k, o in orgs.items() if k != "D"}
    ids["D"] = run_trial(d, target_ppm=600000)  # another protocol, another pool

    alone = a["manager"].pulse.trial_evaluation(ids["A"])
    assert alone["decision"] == "no_recommendation"  # 6/6 against 0/6 does not separate
    assert code(a["manager"].pulse.pooled_trial, ids["A"]) == (409, "no_active_consent")

    pool = a["manager"].pulse.pool_trial(
        ids["A"], partners=[b["org"], c["org"], d["org"]], min_contributors=2
    )
    assert (
        b["manager"].pulse.pool_trial(ids["B"], partners=[a["org"], c["org"]], min_contributors=2)[
            "pool_id"
        ]
        == pool["pool_id"]
    )
    assert (
        d["manager"].pulse.pool_trial(ids["D"], partners=[a["org"]], min_contributors=2)["pool_id"]
        != pool["pool_id"]
    )
    two = a["manager"].pulse.pooled_trial(ids["A"])
    assert two["contributors"] == 2 and two["status"] == "pooled"

    # C consents to A only: A pools three, B still two, and the database hides C from B.
    c["manager"].pulse.pool_trial(ids["C"], partners=[a["org"]], min_contributors=2)
    three = a["manager"].pulse.pooled_trial(ids["A"])
    assert three["contributors"] == 3
    assert three["decision"] == "recommend" and three["recommended"] == "cand"
    assert three["arms"]["cand"]["strata"]["easy"]["units"] == 3 * N
    assert three["can_execute"] is False
    assert "org" not in str(three.keys()) and c["org"] not in str(three)
    assert b["manager"].pulse.pooled_trial(ids["B"])["contributors"] == 2
    assert visible_cells(db, b["org"], c["org"]) == 0
    assert visible_cells(db, a["org"], c["org"]) == 4
    assert visible_cells(db, d["org"], a["org"]) == 0  # A named D, D's pool differs: nothing

    with db.begin() as conn:  # B sees only the partner row naming B, not A's whole list
        conn.execute(text("SELECT set_config('suite.org', :o, true)"), {"o": b["org"]})
        named = (
            conn.execute(
                text("SELECT partner FROM pulse_pool_partners WHERE org=:o"), {"o": a["org"]}
            )
            .scalars()
            .all()
        )
    assert named == [b["org"]]

    # A partner's minimum group size is honoured.
    c["manager"].pulse.pool_trial(ids["C"], partners=[a["org"]], min_contributors=4)
    assert a["manager"].pulse.pooled_trial(ids["A"])["contributors"] == 2

    # Revocation: effective at the next read, counts deleted, consent can be given again.
    b["manager"].pulse.revoke_trial_pool(ids["B"])
    assert code(b["manager"].pulse.revoke_trial_pool, ids["B"]) == (404, "no_active_consent")
    assert visible_cells(db, a["org"], b["org"]) == 0 and visible_cells(db, b["org"], b["org"]) == 0
    after = a["manager"].pulse.pooled_trial(ids["A"])
    assert after == {
        "pool_id": pool["pool_id"],
        "status": "insufficient_contributors",
        "can_execute": False,
    }
    assert code(b["manager"].pulse.pooled_trial, ids["B"]) == (409, "no_active_consent")
    b["manager"].pulse.pool_trial(ids["B"], partners=[a["org"]], min_contributors=2)
    assert a["manager"].pulse.pooled_trial(ids["A"])["contributors"] == 2


def test_pool_refusals(db, orgs):
    a = orgs["A"]
    tid = run_trial(a, units=2)
    assert code(a["manager"].pulse.pool_trial, tid, partners=[a["org"]]) == (422, "self_partner")
    assert code(a["observer"].pulse.pool_trial, tid, partners=[orgs["B"]["org"]])[0] == 403
    assert code(orgs["B"]["manager"].pulse.pool_trial, tid, partners=[a["org"]])[0] in (403, 404)
    with db.begin() as conn:  # writing another organization's row is refused by the policy
        conn.execute(text("SELECT set_config('suite.org', :o, true)"), {"o": orgs["B"]["org"]})
        with pytest.raises(Exception, match="row-level security"):
            conn.execute(
                text("""INSERT INTO pulse_pool_consents(org,pool,trial,min_contributors)
                        VALUES (:o, repeat('a',64), 't', 2)"""),
                {"o": a["org"]},
            )
