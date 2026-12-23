"""Resolve a public A2A card bound to an authorized Signal observation."""

import base64
import json
from hashlib import sha256

import pytest
from ais_client.a2a_discovery import DiscoveryError, resolve_cached_agent

from tests.api.test_federation_api import claim, issuer, nodes, trust  # noqa:F401
from tests.api.test_t75_signal import fact, team  # noqa:F401
from tests.test_a2a_discovery_c3 import card


def test_federated_cached_card_requires_current_agreement(nodes):  # noqa:F811
    manager = nodes()
    publisher = nodes(manager.org, role="observer", modules=("audit",))
    origin = "https://agent.example.test"
    subject = "dns/agent.example.test"
    raw = json.dumps(card(origin + "/a2a")).encode()
    digest = sha256(raw).hexdigest()
    feed = manager.signal.register_feed({"request_id": "dns", "publisher": publisher.key_id})["id"]
    publisher.signal.publish(feed, fact("v1", "card", digest, True))
    artifact = manager.publish_cached_artifact(
        {
            "feed": feed,
            "fact": "card",
            "artifact_sha256": digest,
            "content_b64": base64.b64encode(raw).decode(),
        }
    )
    args = {"feed": feed, "fact": "card", "origin": origin, "federation_subject": subject}
    who = issuer()
    trust(manager, who, namespaces=("dns/",))
    with pytest.raises(DiscoveryError, match="card_federation_no_agreement"):
        resolve_cached_agent(manager, artifact["id"], **args)
    manager.federation.append([claim(who, "1" * 64, subject)])
    with pytest.raises(DiscoveryError, match="card_federation_digest_mismatch"):
        resolve_cached_agent(manager, artifact["id"], **args)
    manager.federation.append([claim(who, digest, subject)])
    report = resolve_cached_agent(manager, artifact["id"], **args)
    assert report["federation"]["subject"] == subject and not report["can_execute"]


def test_cached_card_correction_and_revocation(team):  # noqa:F811
    from backend.core import revoke

    keys, _ = team
    manager, publisher = keys["owner"][1], keys["pub"][1]
    feed = manager.signal.register_feed({"request_id": "card", "publisher": keys["pub"][0]})["id"]
    origin = "https://agent.example.test"
    raw = json.dumps(card(origin + "/a2a")).encode()
    checksum = sha256(raw).hexdigest()
    publisher.signal.publish(feed, fact("v1", "card", checksum + ".v1", True))
    cached = manager.publish_cached_artifact(
        {
            "feed": feed,
            "fact": "card",
            "artifact_sha256": checksum,
            "content_b64": base64.b64encode(raw).decode(),
        }
    )
    args = {"feed": feed, "fact": "card", "origin": origin, "skill_id": "research"}
    resolved = resolve_cached_agent(manager, cached["id"], **args)
    assert resolved["status"] == "advertised" and resolved["integrity"] == "signal_bound_cache"
    assert resolved["validated_seq"] == 1 and not resolved["can_execute"]
    with pytest.raises(DiscoveryError, match="card_cache_scope_mismatch"):
        resolve_cached_agent(manager, cached["id"], **(args | {"fact": "different"}))
    publisher.signal.publish(feed, fact("changed", "card", "different", True, checksum + ".v1"))
    with pytest.raises(DiscoveryError, match="card_cache_unavailable"):
        resolve_cached_agent(manager, cached["id"], **args)
    publisher.signal.publish(feed, fact("renew", "card", checksum + ".v2", True, "different"))
    assert resolve_cached_agent(manager, cached["id"], **args)["validated_seq"] == 3
    revoke(keys["pub"][0])
    with pytest.raises(DiscoveryError, match="card_cache_unavailable"):
        resolve_cached_agent(manager, cached["id"], **args)
