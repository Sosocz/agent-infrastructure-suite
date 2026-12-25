from datetime import UTC, datetime, timedelta

import pytest

from backend.engines.lifecycle import LifecycleRequest, ResourceObservation, classify


def test_current_lease_and_fencing():
    clock = datetime.now(UTC)
    observation = ResourceObservation(
        resource="vm", owner="a" * 32, epoch=2, observed_at=clock, exists=True
    )
    lease = {
        "owner": "a" * 32,
        "epoch": 2,
        "expires_at": (clock + timedelta(seconds=1)).isoformat(),
    }
    assert classify(observation, lease, clock, 30) == "retained"
    assert classify(observation, lease, clock + timedelta(seconds=1), 30) == "orphan_candidate"
    assert classify(observation, lease | {"epoch": 3}, clock, 30) == "unknown"
    assert classify(observation, lease | {"owner": "b" * 32}, clock, 30) == "unknown"
    assert classify(observation, None, clock, 30) == "unknown"
    renewed = lease | {"epoch": 4, "first_epoch": 2}
    assert classify(observation, renewed, clock, 30) == "retained"
    assert classify(observation, renewed, clock + timedelta(seconds=1), 30) == "orphan_candidate"
    assert classify(observation, renewed | {"first_epoch": 3}, clock, 30) == "unknown"
    assert classify(observation, renewed | {"owner": "b" * 32}, clock, 30) == "unknown"
    assert classify(observation, lease, clock + timedelta(seconds=31), 30) == "unknown"
    assert classify(observation, lease, clock - timedelta(seconds=1), 30) == "unknown"
    assert classify(observation.model_copy(update={"exists": False}), lease, clock, 30) == "absent"


def test_inventory_rejects_duplicate_and_naive_time():
    row = {
        "resource": "vm",
        "owner": "a" * 32,
        "epoch": 2,
        "observed_at": datetime.now(UTC),
        "exists": True,
    }
    with pytest.raises(ValueError):
        LifecycleRequest(workspace="b" * 32, observations=[row, row], max_age_seconds=30)
    with pytest.raises(ValueError):
        ResourceObservation(**(row | {"observed_at": datetime.now()}))
