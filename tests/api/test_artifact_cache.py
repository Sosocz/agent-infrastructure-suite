import base64
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from uuid import uuid4

import pytest
from ais_client import APIError, Client

from tests.api.test_t75_restart import server  # noqa:F401
from tests.api.test_t75_signal import fact, team  # noqa:F401


def publish_artifact(keys, *, ttl=86400):
    content = b"independent observed artifact"
    digest = sha256(content).hexdigest()
    owner, publisher = keys["owner"][1], keys["pub"][1]
    feed = owner.signal.register_feed({"request_id": "artifact", "publisher": keys["pub"][0]})["id"]
    publisher.signal.publish(feed, fact("artifact-1", "artifact", digest, True, ttl=ttl))
    payload = {
        "feed": feed,
        "fact": "artifact",
        "artifact_sha256": digest,
        "content_b64": base64.b64encode(content).decode(),
    }
    return owner, publisher, payload


def test_cache_dedup_digest_correction_and_tenant_isolation(team):  # noqa:F811
    from backend.core import issue

    keys, _ = team
    owner, publisher, payload = publish_artifact(keys)
    with ThreadPoolExecutor(4) as pool:
        receipts = list(pool.map(lambda _: owner.publish_cached_artifact(payload), range(4)))
    assert receipts == [receipts[0]] * 4
    receipt = receipts[0]
    fetched = owner.cached_artifact(receipt["id"])
    assert fetched["content_b64"] == payload["content_b64"]
    assert fetched["can_execute"] is False
    _, foreign = issue(uuid4().hex, "manager", ["audit"])
    with Client("http://127.0.0.1", foreign, transport=owner._http._transport) as other:
        with pytest.raises(APIError) as error:
            other.cached_artifact(receipt["id"])
        assert error.value.status == 404
    publisher.signal.publish(
        payload["feed"],
        fact("artifact-2", "artifact", "withdrawn", False, payload["artifact_sha256"]),
    )
    with pytest.raises(APIError) as error:
        owner.cached_artifact(receipt["id"])
    assert error.value.code == "artifact_source_changed"


@pytest.mark.parametrize("reason", ["digest", "expired", "revoked", "authority"])
def test_cache_refuses_invalid_or_withdrawn_evidence(team, reason):  # noqa:F811
    from backend.core import revoke

    keys, _ = team
    owner, _, payload = publish_artifact(keys, ttl=1 if reason == "expired" else 86400)
    if reason == "digest":
        payload["content_b64"] = base64.b64encode(b"modified bytes").decode()
    if reason == "revoked":
        revoke(keys["pub"][0])
    if reason == "authority":
        owner.signal.change_authority(payload["feed"], keys["pub"][0], keys["pub2"][0])
    with pytest.raises(APIError) as error:
        owner.publish_cached_artifact(payload)
    assert (
        error.value.code
        == {
            "digest": "artifact_digest_mismatch",
            "expired": "artifact_source_unusable",
            "revoked": "artifact_authority_unavailable",
            "authority": "artifact_authority_changed",
        }[reason]
    )


@pytest.mark.parametrize("reason", ["revoked", "authority"])
def test_cache_read_rechecks_authority_after_admission(team, reason):  # noqa:F811
    from backend.core import revoke

    keys, _ = team
    owner, _, payload = publish_artifact(keys)
    receipt = owner.publish_cached_artifact(payload)
    if reason == "revoked":
        revoke(keys["pub"][0])
    else:
        owner.signal.change_authority(payload["feed"], keys["pub"][0], keys["pub2"][0])
    with pytest.raises(APIError) as error:
        owner.cached_artifact(receipt["id"])
    assert error.value.code == (
        "artifact_authority_unavailable" if reason == "revoked" else "artifact_authority_changed"
    )


def test_cache_revalidates_correction_after_server_restart(team, server):  # noqa:F811
    keys, _ = team
    _, publisher, payload = publish_artifact(keys)
    with Client(
        f"http://127.0.0.1:{server.port}", keys["owner"][1]._http.headers["X-API-Key"]
    ) as client:
        receipt = client.publish_cached_artifact(payload)
        assert client.cached_artifact(receipt["id"])["content_b64"] == payload["content_b64"]
        server.stop()
        publisher.signal.publish(
            payload["feed"],
            fact("withdrawn", "artifact", "withdrawn", False, payload["artifact_sha256"]),
        )
        server.start()
        with pytest.raises(APIError) as error:
            client.cached_artifact(receipt["id"])
        assert error.value.code == "artifact_source_changed"


def test_cache_refreshes_unchanged_bytes_without_upload(team):  # noqa:F811
    keys, _ = team
    owner, publisher, payload = publish_artifact(keys)
    receipt = owner.publish_cached_artifact(payload)
    digest = payload["artifact_sha256"]
    stale = digest + ".stale-observation"
    publisher.signal.publish(
        payload["feed"], fact("expired", "artifact", stale, True, digest, ttl=1)
    )
    with pytest.raises(APIError) as error:
        owner.cached_artifact(receipt["id"])
    assert error.value.code == "artifact_source_unusable"
    publisher.signal.publish(
        payload["feed"], fact("renewed", "artifact", digest + ".renewed", True, stale)
    )
    renewed = owner.cached_artifact(receipt["id"])
    assert renewed["content_b64"] == payload["content_b64"]
    assert renewed["validated_seq"] == 3
    assert owner.publish_cached_artifact(payload) == receipt
