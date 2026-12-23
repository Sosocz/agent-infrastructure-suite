"""Prospective Pulse trials on PostgreSQL through the public SDK and MCP."""

from uuid import uuid4

import pytest
from ais_client import APIError, Client
from ais_client.mcp import call_tool
from fastapi.testclient import TestClient

from tests.api.test_sdk_products import Bridge

PROTOCOL = "b" * 64


@pytest.fixture
def team(db):
    from backend.core import issue
    from backend.main import app

    org = uuid4().hex
    with TestClient(app) as transport:

        def make(role, tenant=org):
            kid, key = issue(tenant, role, ["audit"])
            return kid, Client("http://127.0.0.1", key, transport=Bridge(transport))

        observer_id, observer = make("observer")
        _, manager = make("manager")
        _, outsider = make("manager", uuid4().hex)
        with manager, observer, outsider:
            yield manager, observer, observer_id, outsider


def protocol(**extra):
    return {
        "request_id": "trial",
        "capability": "solve",
        "protocol_sha256": PROTOCOL,
        "arms": {"base": "m1", "cand": "m2"},
        "baseline": "base",
        "strata": {"easy": 1, "hard": 1},
        "target_ppm": 500000,
        "retire_below_ppm": 100000,
        "risk_ppm": 100000,
        "units_per_stratum": 12,
        "criterion_sha256": None,
        "ttl_seconds": 3600,
        "wait_seconds": 0,
    } | extra


def session(manager, observer_id, name, model, n=12, **extra):
    items = {f"{name}-e{i}": 1 for i in range(n)} | {f"{name}-h{i}": 1 for i in range(n)}
    spec = {
        "request_id": name,
        "model_revision": model,
        "capability": "solve",
        "protocol_sha256": PROTOCOL,
        "observer": observer_id,
        "target_ppm": 500000,
        "ttl_seconds": 3600,
        "items": items,
        "strata": {i: ("easy" if "-e" in i else "hard") for i in items},
    } | extra
    return manager.pulse.register_session(spec)["id"], sorted(items)


def report(observer, sid, items, success):
    for item in items:
        observer.pulse.record_verified_outcome(
            sid,
            {
                "event_id": "o-" + item,
                "item": item,
                "previous_revision": 0,
                "outcome": "success" if success(item) else "failure",
                "evidence_sha256": uuid4().hex * 2,
            },
        )


def code(fn, *args):
    with pytest.raises(APIError) as err:
        fn(*args)
    return err.value.status, err.value.code


def test_prospective_trial_recommends_on_the_fixed_sample(team):
    manager, observer, observer_id, outsider = team
    early, _ = session(manager, observer_id, "early", "m2")  # before the freeze
    trial = manager.pulse.freeze_trial(protocol())
    assert manager.pulse.freeze_trial(protocol()) == trial
    assert code(manager.pulse.freeze_trial, protocol(target_ppm=600000)) == (
        409,
        "request_id_conflict",
    )
    assert code(manager.pulse.attach_trial_session, trial["id"], early) == (
        422,
        "session_before_freeze",
    )

    base, base_items = session(manager, observer_id, "b", "m1")
    cand, cand_items = session(manager, observer_id, "c", "m2")
    first = manager.pulse.attach_trial_session(trial["id"], base)
    assert manager.pulse.attach_trial_session(trial["id"], base) == first
    manager.pulse.attach_trial_session(trial["id"], cand)

    interim = manager.pulse.trial_evaluation(trial["id"])
    assert interim["decision"] == "no_recommendation"  # every unit pending: either value
    assert interim["arms"]["cand"]["predicted_upper_ppm"] == 1_000_000

    # Exact bounds at risk 10 %: 12/12 gives a lower bound near 0.69, 0/12 an upper near 0.31.
    report(observer, base, base_items, lambda i: False)
    report(observer, cand, cand_items, lambda i: True)
    result = manager.pulse.trial_evaluation(trial["id"])
    assert result["decision"] == "recommend" and result["recommended"] == "cand"
    assert result["can_execute"] is False and result["automatic_selection"] is False
    assert result["plan_sha256"] == trial["plan_sha256"] and result["sessions"] == [base, cand]

    # A historical view never sees evidence received later.
    past = manager.pulse.trial_evaluation(trial["id"], as_of_us=interim["evaluated_at_us"])
    assert past["arms"] == interim["arms"]

    # MCP returns the same evaluation, and another organization sees nothing.
    via_mcp = call_tool(manager, "ais_audit_trial_evaluation", {"trial_id": trial["id"]})
    assert via_mcp["structuredContent"]["recommended"] == "cand"
    assert code(outsider.pulse.trial_evaluation, trial["id"])[0] in (403, 404)


def test_cherry_picking_and_mismatches_are_refused(team):
    manager, observer, observer_id, _ = team
    trial = manager.pulse.freeze_trial(protocol(request_id="t2"))
    seen, items = session(manager, observer_id, "seen", "m2")
    report(observer, seen, items[:1], lambda i: True)
    assert code(manager.pulse.attach_trial_session, trial["id"], seen) == (
        409,
        "session_has_evidence",
    )
    other, _ = session(manager, observer_id, "x", "m2", protocol_sha256="c" * 64)
    assert code(manager.pulse.attach_trial_session, trial["id"], other) == (
        422,
        "protocol_mismatch",
    )
    bound, _ = session(
        manager, observer_id, "v", "m2", verify={"revision": "r1", "criterion_sha256": "7" * 64}
    )
    assert code(manager.pulse.attach_trial_session, trial["id"], bound) == (
        422,
        "evidence_rule_mismatch",
    )
    short, _ = session(manager, observer_id, "z", "m2", ttl_seconds=60)
    assert code(manager.pulse.attach_trial_session, trial["id"], short) == (
        422,
        "maturation_mismatch",
    )
    stray, _ = session(manager, observer_id, "y", "m9")
    assert code(manager.pulse.attach_trial_session, trial["id"], stray) == (
        422,
        "model_revision_not_an_arm",
    )
    bare = manager.pulse.register_session(
        {
            "request_id": "bare",
            "model_revision": "m1",
            "capability": "solve",
            "protocol_sha256": PROTOCOL,
            "observer": observer_id,
            "target_ppm": 500000,
            "ttl_seconds": 3600,
            "items": {"a": 1},
        }
    )["id"]
    assert code(manager.pulse.attach_trial_session, trial["id"], bare) == (
        422,
        "strata_outside_protocol",
    )
    assert code(observer.pulse.freeze_trial, protocol(request_id="t3"))[0] == 403
    assert code(manager.pulse.freeze_trial, protocol(request_id="t4", baseline="zz"))[0] == 422
    bad = protocol(request_id="t5", target_ppm=300000, retire_below_ppm=900000)
    assert code(manager.pulse.freeze_trial, bad)[0] == 422
