from hashlib import sha256
from uuid import uuid4

import pytest
from ais_client import APIError, Client, mcp

from tests.api.test_artifact_cache import publish_artifact
from tests.api.test_t75_signal import fact, team  # noqa:F401


def test_revalidate_local_bytes_in_input_order_without_redownload(team):  # noqa:F811
    from backend.core import issue, revoke

    keys, _ = team
    manager, publisher, payload = publish_artifact(keys)
    check = manager.check_cached_artifacts
    items = []
    for i in range(3):
        name = f"file-{i}"
        publisher.signal.publish(
            payload["feed"], fact(name, name, payload["artifact_sha256"], True)
        )
        receipt = manager.publish_cached_artifact(payload | {"fact": name})
        items.insert(0, {"id": receipt["id"], "artifact_sha256": payload["artifact_sha256"]})
    data = check(items)
    assert not data["can_execute"] and "content_b64" not in str(data)
    assert [r["validated_seq"] for r in data["items"]] == [4, 3, 2]
    result = mcp.call_tool(manager, "ais_audit_cache_check", {"items": items})
    assert result["structuredContent"]["items"] == data["items"]
    with pytest.raises(APIError) as err:
        check(items + [items[0]])
    assert err.value.status == 422
    with pytest.raises(APIError) as err:
        check([items[0] | {"artifact_sha256": sha256(b"wrong").hexdigest()}])
    assert err.value.code == "local_digest_mismatch"
    _, key = issue(uuid4().hex, "manager", ["audit"])
    with (
        Client("http://127.0.0.1", key, transport=manager._http._transport) as other,
        pytest.raises(APIError) as err,
    ):
        other.check_cached_artifacts(items)
    assert err.value.status == 404
    publisher.signal.publish(
        payload["feed"], fact("changed", "file-0", "missing", False, payload["artifact_sha256"])
    )
    with pytest.raises(APIError) as err:
        check(items)
    assert err.value.code == "artifact_source_changed"
    assert len(check(items[:2])["items"]) == 2
    revoke(keys["pub"][0])
    with pytest.raises(APIError) as err:
        check(items[:2])
    assert err.value.code == "artifact_authority_unavailable"
