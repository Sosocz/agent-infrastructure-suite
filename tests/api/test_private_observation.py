import json

import httpx
import pytest
from ais_client.private_observation import PrivateObserver

from integrations.verify.private import publish_private_claim, read_private_claim
from tests.api.test_t75_signal import team  # noqa:F401


def setup(keys):
    publisher, recorder = keys["pub"][1], keys["owner"][1]
    feed = recorder.signal.register_feed(
        {
            "request_id": "private",
            "publisher": keys["pub"][0],
        }
    )["id"]
    return publisher, recorder, feed


def test_private_inputs_stay_local_and_report_is_scope_bound(team, tmp_path, monkeypatch):  # noqa:F811
    keys, _ = team
    publisher, recorder, feed = setup(keys)
    private = tmp_path / "source.json"
    private.write_text(json.dumps({"person": "PRIVATE-SENTINEL-9274", "credit": 71}))
    transmitted = []
    publish = publisher.signal.publish
    record = recorder.publish_cached_artifact

    def observe(feed, spec):
        transmitted.append(spec)
        return publish(feed, spec)

    def cache(spec):
        transmitted.append(spec)
        return record(spec)

    monkeypatch.setattr(publisher.signal, "publish", observe)
    monkeypatch.setattr(recorder, "publish_cached_artifact", cache)
    receipt = publish_private_claim(
        publisher,
        recorder,
        feed=feed,
        fact="eligible",
        predicate=lambda: json.loads(private.read_text())["credit"] >= 50,
    )
    assert receipt["status"] == "published"
    assert "PRIVATE-SENTINEL-9274" not in json.dumps(transmitted)
    verdict = read_private_claim(recorder, receipt["artifact_id"], feed=feed, fact="eligible")
    assert verdict["status"] == "confirmed" and verdict["can_execute"] is False
    assert (
        read_private_claim(recorder, receipt["artifact_id"], feed=feed, fact="other-predicate")[
            "status"
        ]
        == "unknown"
    )
    negative = publish_private_claim(
        publisher,
        recorder,
        feed=feed,
        fact="eligible",
        previous_version=receipt["source_version"],
        predicate=lambda: False,
    )
    assert (
        read_private_claim(recorder, negative["artifact_id"], feed=feed, fact="eligible")["status"]
        == "refuted"
    )
    assert (
        read_private_claim(recorder, receipt["artifact_id"], feed=feed, fact="eligible")["status"]
        == "unknown"
    )


def test_missing_private_result_withdraws_previous_report(team):  # noqa:F811
    keys, _ = team
    publisher, recorder, feed = setup(keys)
    prior = publish_private_claim(
        publisher,
        recorder,
        feed=feed,
        fact="eligible",
        predicate=lambda: True,
    )

    def unavailable():
        raise OSError("private exception containing PRIVATE-SENTINEL")

    missing = publish_private_claim(
        publisher,
        recorder,
        feed=feed,
        fact="eligible",
        predicate=unavailable,
        previous_version=prior["source_version"],
    )
    assert missing["status"] == "unknown"
    assert "PRIVATE-SENTINEL" not in json.dumps(missing)
    assert (
        read_private_claim(recorder, prior["artifact_id"], feed=feed, fact="eligible")["status"]
        == "unknown"
    )


def test_private_report_is_unknown_when_authority_is_revoked(team):  # noqa:F811
    from backend.core import revoke

    keys, _ = team
    publisher, recorder, feed = setup(keys)
    prior = publish_private_claim(
        publisher,
        recorder,
        feed=feed,
        fact="eligible",
        predicate=lambda: True,
    )
    revoke(keys["pub"][0])
    assert (
        read_private_claim(recorder, prior["artifact_id"], feed=feed, fact="eligible")["status"]
        == "unknown"
    )
    refused = publish_private_claim(
        publisher,
        recorder,
        feed=feed,
        fact="eligible",
        predicate=lambda: True,
        previous_version=prior["source_version"],
    )
    assert refused["status"] == "unknown"


def test_private_observer_recovers_signal_and_cache_without_requerying(team, tmp_path, monkeypatch):  # noqa:F811
    keys, _ = team
    publisher, recorder, feed = setup(keys)
    queries = []

    def predicate():
        queries.append("input-read")
        return True

    args = {
        "feed": feed,
        "fact": "eligible",
        "predicate": predicate,
        "predicate_id": "policy-v1",
        "state_path": tmp_path / "observer.json",
    }
    publish = publisher.signal.publish
    cache = recorder.publish_cached_artifact

    def lose_signal(*args, **kwargs):
        publish(*args, **kwargs)
        raise httpx.ReadTimeout("PRIVATE-SENTINEL")

    def lose_cache(*args, **kwargs):
        cache(*args, **kwargs)
        raise httpx.ReadTimeout("PRIVATE-SENTINEL")

    with monkeypatch.context() as patch:
        patch.setattr(publisher.signal, "publish", lose_signal)
        assert PrivateObserver(publisher, recorder, **args).poll()["status"] == "pending"
    with monkeypatch.context() as patch:
        patch.setattr(recorder, "publish_cached_artifact", lose_cache)
        assert PrivateObserver(publisher, recorder, **args).poll()["status"] == "pending"
    got = PrivateObserver(publisher, recorder, **args).poll()
    assert got["status"] == "published" and got["recovered_pending"]
    assert queries == ["input-read"]
    assert len(recorder.signal.changes(feed)["events"]) == 1
    assert (
        read_private_claim(recorder, got["artifact_id"], feed=feed, fact="eligible")["status"]
        == "confirmed"
    )
    assert "PRIVATE-SENTINEL" not in args["state_path"].read_text()
    with pytest.raises(ValueError, match="another private observation"):
        PrivateObserver(publisher, recorder, **(args | {"predicate_id": "other"})).poll()


def test_private_observer_expired_pending_observation_can_be_reobserved(
    team,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    from backend.engines.recheck import RecheckFact

    keys, _ = team
    publisher, recorder, feed = setup(keys)
    args = {
        "feed": feed,
        "fact": "eligible",
        "predicate": lambda: True,
        "predicate_id": "fixed",
        "state_path": tmp_path / "expired.json",
    }
    with monkeypatch.context() as patch:
        patch.setattr(RecheckFact, "state", lambda *_: "stale")
        expired = PrivateObserver(publisher, recorder, **args).poll()
    assert expired["status"] == "unknown"
    fresh = PrivateObserver(publisher, recorder, **args).poll()
    assert fresh["status"] == "published"
    assert (
        recorder.signal.changes(feed)["events"][1]["previous_version"] == expired["source_version"]
    )
