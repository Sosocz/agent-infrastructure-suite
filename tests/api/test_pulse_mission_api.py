from tests.api.test_t75_pulse_verify import RULE, world  # noqa:F401
from tests.api.test_t77_pulse_trial import code, protocol, report, session, team  # noqa:F401


def test_mission_precommits_cells_risk_and_adaptive_budget(team):  # noqa:F811
    manager, observer, oid, tenant = team
    trial = manager.pulse.freeze_trial(protocol())
    path = "audit/pulse/missions"
    spec = {
        "request_id": "mission",
        "mission_sha256": "a" * 64,
        "target_ppm": 100000,
        "risk_ppm": 25000,
        "budget": 24,
        "unit": "units",
        "probe_model": {
            "prior": [{"ability_milli": -1000, "weight": 1}, {"ability_milli": 1000, "weight": 1}],
            "success_ppm": {"easy": [200000, 900000], "hard": [400000, 700000]},
        },
        "requirements": {
            k: {
                "trial_id": trial["id"],
                "arm": "cand",
                "stratum": k,
                "minimum_ppm": 400000,
                "unit_cost": 1,
                "require_verified": False,
            }
            for k in ("easy", "hard")
        },
    }
    assert code(manager._call, "POST", path, spec | {"risk_ppm": 20000})[0] == 422
    stricter = spec | {
        "requirements": {k: v | {"require_verified": True} for k, v in spec["requirements"].items()}
    }
    assert code(manager._call, "POST", path, stricter)[0] == 422
    mission = manager._call("POST", path, spec)
    url = path + "/" + mission["id"]
    assert code(tenant._call, "GET", url)[0] == 404
    assert code(observer._call, "GET", url)[0] == 403
    before = manager._call("GET", url)
    assert before["decision"] == "continue" and before["next_cell"] in ("easy", "hard")
    assert (
        before["model_based_variance_reduction"]["easy"]
        > before["model_based_variance_reduction"]["hard"]
    )
    assert before["risk_used_ppm"] == "25000" and before["joint_lower_ppm"] == 0
    sid, items = session(manager, oid, "mission-sample", "m2")
    manager.pulse.attach_trial_session(trial["id"], sid)
    assert manager._call("POST", path, spec) == mission
    assert code(manager._call, "POST", path, spec | {"request_id": "late"}) == (
        409,
        "trial_already_started",
    )
    interim = manager._call("GET", url)
    assert interim["decision"] == "resolve_evidence" and interim["spent"] == 24
    report(observer, sid, items, lambda _: True)
    result = manager._call("GET", url)
    assert result["decision"] == "qualified" and result["stop_new_observations"]
    assert result["joint_lower_ppm"] >= spec["target_ppm"] and not result["can_execute"]


def test_mission_reads_current_verify_revocation_without_rewriting_session(world):  # noqa:F811
    trial = world.pman.pulse.freeze_trial(
        protocol(
            capability="tests-pass",
            protocol_sha256="a" * 64,
            criterion_sha256=RULE,
            strata={"easy": 1},
            units_per_stratum=1,
        )
    )
    path = "audit/pulse/missions"
    spec = {
        "request_id": "verified-mission",
        "mission_sha256": "b" * 64,
        "target_ppm": 100000,
        "risk_ppm": 25000,
        "budget": 1,
        "unit": "units",
        "requirements": {
            "test": {
                "trial_id": trial["id"],
                "arm": "base",
                "stratum": "easy",
                "minimum_ppm": 0,
                "unit_cost": 1,
            }
        },
    }
    frozen = world.pman._call("POST", path, spec)
    sid = world.session(["u"], strata={"u": "easy"})
    world.pman.pulse.attach_trial_session(trial["id"], sid)
    job = world.mission("u", "success")
    world.observe(sid, "u", job)
    url = path + "/" + frozen["id"]
    first = world.pman._call("GET", url)
    assert first["cells"]["test"]["successes"] == 1
    world.vman.verify.revoke(job, "invalid")
    second = world.pman._call("GET", url)
    assert second["cells"]["test"]["successes"] == 0 and second["cells"]["test"]["unknown"] == 1
    assert second["joint_lower_ppm"] == 0 and second["decision"] == "resolve_evidence"
