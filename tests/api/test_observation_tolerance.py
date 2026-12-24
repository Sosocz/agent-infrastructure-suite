"""Measurement readings agree as text by default, or within a tolerance written into the hashed contract."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from ais_client import APIError, Client

from tests.api.test_sdk_products import URL, transport  # noqa: F401


@pytest.fixture
def measure(transport):  # noqa: F811
    from backend.core import issue

    def run(collected, reviewed, tolerance=None):
        org = uuid4().hex
        keys = [issue(org, role, ["sync"]) for role in ("manager", "agent", "reviewer")]
        manager, agent, reviewer = (Client(URL, k[1], transport=transport) for k in keys)
        ws = manager.sync("create_workspace", request_id="ws", members=[k[0] for k in keys[1:]])[
            "workspace"
        ]
        spec = {
            "request_id": "room",
            "workspace": ws,
            "measurement": "temperature",
            "unit": "celsius",
            "max_age_seconds": 60,
            "deadline": (datetime.now(UTC) + timedelta(minutes=3)).isoformat(),
        } | ({"tolerance": tolerance} if tolerance else {})
        obs = manager.request_observation(spec)["id"]
        epoch = agent.sync("claim_task", request_id="c", workspace=ws, task=obs, revision=1)[
            "epoch"
        ]
        reading = {
            "revision": 1,
            "epoch": epoch,
            "observed_at": datetime.now(UTC).isoformat(),
            "evidence_sha256": "a" * 64,
        }
        try:
            agent.collect_observation(obs, reading | {"value": collected})
            reviewer.validate_observation(
                obs, reading | {"value": reviewed, "evidence_sha256": "b" * 64}
            )
        except APIError as error:
            return error.code
        return manager.observation_status(obs)["observation_verified"]

    return run


def test_within_the_contracted_tolerance_is_verified(measure):
    assert measure("21.5", "21.8", tolerance="0.5") is True
    assert measure("21.5", "22.0", tolerance="0.5") is True  # the bound itself, exact in decimal


def test_beyond_the_tolerance_is_a_mismatch(measure):
    assert measure("21.5", "22.01", tolerance="0.5") == "measurement_mismatch"


def test_a_tolerance_requires_numbers(measure):
    assert measure("warm", "warm", tolerance="0.5") == "numeric_reading_required"


def test_without_tolerance_readings_must_be_equal_as_text(measure):
    assert measure("21.5", "21.5") is True
    assert measure("21.5", "21.50") == "measurement_mismatch"
