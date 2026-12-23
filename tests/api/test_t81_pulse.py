from ais_client import mcp

from tests.api.test_t77_pulse_trial import code, protocol, report, session, team  # noqa:F401


def test_monitor_uses_frozen_cell_and_recorded_observations(team):  # noqa:F811
    manager, observer, oid, tenant = team
    trial = manager.pulse.freeze_trial(protocol(target_ppm=990000, units_per_stratum=8))["id"]
    args = trial, "cand", "easy"
    assert code(tenant.pulse.trial_monitor, *args)[0] == 404
    assert code(observer.pulse.trial_monitor, *args)[0] == 403
    assert code(manager.pulse.trial_monitor, trial, "bad", "easy")[0] == 422
    assert manager.pulse.trial_monitor(*args)["units"] == 0
    sid, items = session(manager, oid, "monitor", "m2", n=9)
    manager.pulse.attach_trial_session(trial, sid)
    pending = manager.pulse.trial_monitor(*args)
    assert (pending["unknown"], pending["upper_ppm"], pending["lower_ppm"]) == (8, 1000000, 0)
    assert pending["first_drift_unit"] is None
    report(observer, sid, items, lambda item: "-h" in item)
    current = manager.pulse.trial_monitor(*args)
    assert current["failures"] == 8 and current["first_drift_unit"] <= 8
    assert current["upper_ppm"] < 990000 and current["risk_divisor"] == 8
    assert current["advisory_only"] and not current["can_execute"]
    tool = mcp.call_tool(
        manager, "ais_audit_trial_monitor", {"trial_id": trial, "arm": "cand", "stratum": "hard"}
    )
    other = tool["structuredContent"]
    assert other["successes"] == 8 and other["first_drift_unit"] is None
    assert mcp.TOOLS["ais_audit_trial_monitor"][3] is True
