"""T75: compare cohorts of equal maturity; task mix alone must not look like a regression."""

import time

import pytest
from fastapi.testclient import TestClient

from tests.api.test_t75_pulse_verify import World, h


@pytest.fixture
def world(db):
    from backend.main import app

    with TestClient(app) as transport:
        yield World(transport)


def cohort(world, name, mix, **extra):
    """mix: {stratum: (units, successes, failures)}. Remaining units stay without evidence."""
    items, strata, plan = {}, {}, []
    for stratum, (n, s, f) in mix.items():
        for i in range(n):
            unit = f"{stratum}-{i:03}"
            items[unit], strata[unit] = 1, stratum
            if i < s:
                plan.append((unit, "success"))
            elif i < s + f:
                plan.append((unit, "failure"))
    spec = {
        "request_id": name,
        "model_revision": name,
        "capability": "tests-pass",
        "protocol_sha256": "a" * 64,
        "observer": world.pobs_id,
        "target_ppm": 800000,
        "ttl_seconds": 3600,
        "items": items,
        "strata": strata,
    } | extra
    sid = world.pman.pulse.register_session(spec)["id"]
    return sid, plan


def record(world, sid, plan):
    for unit, outcome in plan:
        world.pobs.pulse.record_verified_outcome(
            sid,
            {
                "event_id": unit,
                "item": unit,
                "previous_revision": 0,
                "outcome": outcome,
                "evidence_sha256": h(sid, unit),
            },
        )


def raw_rate(mix):
    return sum(s for _, s, _ in mix.values()) / sum(n for n, _, _ in mix.values())


def test_mix_shift_is_not_degradation(world):
    before = {"easy": (80, 76, 4), "hard": (20, 13, 7)}
    after = {"easy": (20, 19, 1), "hard": (80, 52, 28)}
    assert (round(raw_rate(before), 2), round(raw_rate(after), 2)) == (0.89, 0.71)
    a, plan_a = cohort(world, "m1", before)
    b, plan_b = cohort(world, "m2", after)
    record(world, a, plan_a)
    record(world, b, plan_b)
    out = world.pman.pulse.compare_standardized(a, b)
    assert out["comparable"] and out["mix_shift"]
    assert out["raw_change"] == "lower" and out["raw_delta_max_ppm"] == -180000
    assert out["cohort_change"] == "equal" and out["delta_min_ppm"] == out["delta_max_ppm"] == 0
    assert {k: v["change"] for k, v in out["strata"].items()} == {"easy": "equal", "hard": "equal"}
    # The historical same-units comparison refuses different cohorts.
    with pytest.raises(Exception, match="unmatched_cohorts"):
        world.pman.pulse.compare_sessions(a, b)


def test_real_drop_inside_a_stratum_is_lower(world):
    a, plan_a = cohort(world, "m1", {"easy": (10, 9, 1), "hard": (10, 8, 2)})
    b, plan_b = cohort(world, "m2", {"easy": (10, 9, 1), "hard": (10, 2, 8)})
    record(world, a, plan_a)
    record(world, b, plan_b)
    out = world.pman.pulse.compare_standardized(a, b)
    assert out["cohort_change"] == "lower" and not out["mix_shift"]
    assert out["strata"]["hard"]["change"] == "lower" and out["strata"]["easy"]["change"] == "equal"
    # Pooled weights 1/2: (9+2)/20 - (9+8)/20 = -0.3 exactly.
    assert out["delta_min_ppm"] == out["delta_max_ppm"] == -300000


def test_non_comparable_cases(world):
    a, plan_a = cohort(world, "m1", {"easy": (4, 4, 0), "hard": (4, 1, 3)})
    b, _ = cohort(world, "m2", {"easy": (8, 7, 1)})
    record(world, a, plan_a)
    out = world.pman.pulse.compare_standardized(a, b)
    assert not out["comparable"] and out["reasons"] == ["no_common_support"]
    assert "cohort_change" not in out or out["cohort_change"] is None
    c, _ = cohort(world, "m3", {"easy": (4, 4, 0), "hard": (4, 1, 3)}, protocol_sha256="b" * 64)
    assert world.pman.pulse.compare_standardized(a, c)["reasons"] == ["protocol_sha256"]
    d = world.pman.pulse.register_session(
        {
            "request_id": "nostrata",
            "model_revision": "x",
            "capability": "tests-pass",
            "protocol_sha256": "a" * 64,
            "observer": world.pobs_id,
            "target_ppm": 800000,
            "ttl_seconds": 3600,
            "items": {"u": 1},
        }
    )["id"]
    assert world.pman.pulse.compare_standardized(a, d)["reasons"] == ["strata_missing"]


def test_equal_maturity_excludes_late_evidence(world):
    mix = {"easy": (3, 3, 0), "hard": (3, 0, 3)}
    a, plan_a = cohort(world, "old", mix)
    time.sleep(1.2)
    record(world, a, plan_a)  # all evidence arrives after more than 1.2 s of age
    b, plan_b = cohort(world, "young", mix)
    record(world, b, plan_b)
    out = world.pman.pulse.compare_standardized(a, b)
    assert out["maturity_us"] < 1_200_000
    assert out["late_evidence_excluded"] == {"baseline": 6, "candidate": 0}
    assert out["cohort_change"] == "indeterminate"
