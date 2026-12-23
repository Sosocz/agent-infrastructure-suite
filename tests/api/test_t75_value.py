"""T75: the value benchmark keeps its measured properties (no model call)."""

import pytest
from fastapi.testclient import TestClient

from research.program.t75_value import run
from tests.api.test_t75_pulse_verify import World


@pytest.fixture
def world(db):
    from backend.main import app

    with TestClient(app) as transport:
        yield World(transport)


def test_value_against_sql_registry(world):
    out = run(world)
    assert out["pulse_rejections"] == {
        "r12:u12": "outcome_mismatch",
        "r13:u13": "revision_mismatch",
        "r14:u14": "verify_open",
        "r15:u00": "reused_evidence",
    }
    for name, point in out["checkpoints"].items():
        assert point["false_successes"]["ais"] == point["missed_successes"]["ais"] == 0, name
        assert point["false_successes"]["diligent_sql"] == 0, name
        assert point["false_successes"]["naive_sql"] >= 3, name
        assert point["consumer_calls_total"]["ais"] == 1
        assert point["consumer_calls_total"]["diligent_sql"] == 15
    assert out["checkpoints"]["after_revocation"]["false_successes"]["naive_sql"] == 4
    assert out["correction_reflected_on_first_read_after_revocation"]["naive_sql"] is False
    lines = out["second_consumer_code_lines"]
    assert lines["ais"] < lines["naive_sql"] < lines["diligent_sql"]
