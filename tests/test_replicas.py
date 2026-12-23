from hashlib import sha256
from threading import Event

import pytest
from ais_client.replicas import NoValidReplica, fetch

GOOD = b"content"
DIGEST = sha256(GOOD).hexdigest()


def broken():
    raise ConnectionError("secret detail")


def test_corrupt_and_failing_replicas_are_skipped():
    data, report = fetch(
        DIGEST,
        {"bad": lambda: b"forged", "down": broken, "text": lambda: "content", "ok": lambda: GOOD},
    )
    assert data == GOOD
    assert report == {
        "replica": "ok",
        "attempts": {
            "bad": "wrong_content",
            "down": "ConnectionError",
            "text": "wrong_content",
            "ok": "served",
        },
    }


def test_slow_replica_is_hedged_and_a_healthy_one_is_asked_alone():
    release, asked = Event(), []

    def slow():
        release.wait(5)
        return GOOD

    def fast():
        asked.append(1)
        return GOOD

    data, report = fetch(DIGEST, {"slow": slow, "fast": fast}, hedge_seconds=0.02)
    release.set()
    assert data == GOOD and report["replica"] == "fast"
    asked.clear()
    assert fetch(DIGEST, {"first": lambda: GOOD, "fast": fast}, hedge_seconds=1)[1]["attempts"] == {
        "first": "served"
    }
    assert not asked


def test_no_valid_copy_or_no_answer_in_time():
    with pytest.raises(NoValidReplica) as err:
        fetch(DIGEST, {"a": lambda: b"x", "b": broken})
    assert err.value.attempts == {"a": "wrong_content", "b": "ConnectionError"}
    assert "secret" not in str(err.value)
    release = Event()
    with pytest.raises(NoValidReplica) as err:
        fetch(DIGEST, {"a": lambda: release.wait(5)}, timeout_seconds=0.05)
    release.set()
    assert err.value.attempts == {"a": "pending"}
    for bad in (("x", {"a": broken}), (DIGEST, {})):
        with pytest.raises(ValueError):
            fetch(*bad)
