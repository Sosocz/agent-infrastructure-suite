"""Publish a fixed, host-authorized predicate without uploading its private inputs.

The host owns the predicate and its feed/fact identity. Remote callers cannot
submit code or choose another query. Its Boolean result is intentionally disclosed.
The source's honesty and the privacy of repeated observations require separate policy.
"""

import base64
import json
import os
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import httpx

from . import APIError
from ._checkpoint import atomic_save, locked

REPORTS = {
    True: b'{"format":"ais_private_boolean_v1","value":true}',
    False: b'{"format":"ais_private_boolean_v1","value":false}',
    None: b'{"format":"ais_private_boolean_v1","value":null}',
}


def evaluate(predicate):
    try:
        value = predicate()
    except Exception:  # noqa: BLE001 - private exception text must stay at the source
        value = None
    if type(value) is not bool:
        value = None
    return value


def publication(value, fact, previous_version, ttl_seconds):
    report = REPORTS[value]
    checksum = sha256(report).hexdigest()
    event_id = uuid4().hex
    version = checksum + "." + event_id
    return {
        "event_id": event_id,
        "fact": fact,
        "previous_version": previous_version,
        "version": version,
        "observed_at": datetime.now(UTC).isoformat(),
        "ttl_seconds": ttl_seconds,
        "present": value is not None,
        "invalidated": value is None,
    }


def cache_spec(feed, fact, value):
    report = REPORTS[value]
    return {
        "feed": feed,
        "fact": fact,
        "artifact_sha256": sha256(report).hexdigest(),
        "content_b64": base64.b64encode(report).decode("ascii"),
    }


def publish_private_claim(
    publisher, recorder, *, feed, fact, predicate, previous_version=None, ttl_seconds=60
):
    """Run a trusted local callable. A missing result invalidates the previous observation."""
    value = evaluate(predicate)
    event = publication(value, fact, previous_version, ttl_seconds)
    try:
        publisher.signal.publish(feed, event)
        if value is None:
            return {"status": "unknown", "source_version": event["version"], "can_execute": False}
        receipt = recorder.publish_cached_artifact(cache_spec(feed, fact, value))
    except (APIError, httpx.TransportError):
        return {"status": "unknown", "can_execute": False}
    return {
        "status": "published",
        "artifact_id": receipt["id"],
        "source_version": event["version"],
        "can_execute": False,
    }


class PrivateObserver:
    """A fixed host-authorized Boolean with durable Signal and cache retries.

    The operator supplies a stable predicate_id identifying the local policy and
    changes it whenever the predicate definition changes. The raw input, callable
    code and exception details never enter the checkpoint or AIS.
    """

    def __init__(
        self,
        publisher,
        recorder,
        *,
        feed: str,
        fact: str,
        predicate,
        predicate_id: str,
        state_path: str | os.PathLike,
        ttl_seconds: int = 60,
    ):
        if not isinstance(predicate_id, str) or not predicate_id or not callable(predicate):
            raise ValueError("fixed local predicate and identity required")
        if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 10**12:
            raise ValueError("invalid TTL")
        self.publisher, self.recorder = publisher, recorder
        self.feed, self.fact, self.predicate, self.ttl = feed, fact, predicate, ttl_seconds
        self.path = Path(state_path)
        self.scope = sha256(
            json.dumps(
                ["ais_private_observer_v1", feed, fact, predicate_id, ttl_seconds],
                separators=(",", ":"),
            ).encode()
        ).hexdigest()

    def _load(self):
        if not self.path.exists():
            return {"scope": self.scope, "version": None, "pending": None}
        state = json.loads(self.path.read_text(encoding="utf-8"))
        if state.get("scope") != self.scope:
            raise ValueError("checkpoint belongs to another private observation")
        if (pending := state["pending"]) is not None:
            value, event = pending["value"], pending["event"]
            if (
                value is not None
                and type(value) is not bool
                or event["fact"] != self.fact
                or event["previous_version"] != state["version"]
                or event["version"] != sha256(REPORTS[value]).hexdigest() + "." + event["event_id"]
            ):
                raise ValueError("invalid private pending observation")
        return state

    def poll(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with locked(self.path):
            state = self._load()
            pending = state["pending"]
            recovered = pending is not None
            if pending is None:
                value = evaluate(self.predicate)
                pending = {
                    "value": value,
                    "event": publication(value, self.fact, state["version"], self.ttl),
                }
                state["pending"] = pending
                atomic_save(self.path, state)
            value, event = pending["value"], pending["event"]
            result = {
                "status": "unknown",
                "source_version": event["version"],
                "recovered_pending": recovered,
                "can_execute": False,
            }
            try:
                receipt = self.publisher.signal.publish(self.feed, event)
                if (
                    receipt["event_id"] != event["event_id"]
                    or receipt["version"] != event["version"]
                ):
                    raise ValueError("unexpected Signal receipt")
                if value is not None:
                    try:
                        cached = self.recorder.publish_cached_artifact(
                            cache_spec(self.feed, self.fact, value)
                        )
                        result.update(status="published", artifact_id=cached["id"])
                    except APIError as error:
                        # A publication recovered after expiry cannot supply a fresh artifact.
                        # It is safe to advance to that acknowledged version and observe anew.
                        if error.code != "artifact_source_unusable":
                            raise
            except APIError as error:
                return {
                    "status": "blocked"
                    if 400 <= error.status < 500 and error.status != 429
                    else "pending",
                    "signal_status": error.status,
                    "can_execute": False,
                }
            except httpx.TransportError:
                return {"status": "pending", "can_execute": False}
            state.update(version=event["version"], pending=None)
            atomic_save(self.path, state)
            return result


def read_private_claim(client, artifact_id, *, feed, fact):
    """Read the scoped Boolean after current authority and freshness checks."""
    unknown = {"status": "unknown", "can_execute": False}
    try:
        report = client.cached_artifact(artifact_id)
    except (APIError, httpx.TransportError):
        return unknown
    if report["feed"] != feed or report["fact"] != fact:
        return unknown
    # Exact versioned byte representations reject ambiguous or extra report fields.
    for value, encoded in REPORTS.items():
        if value is not None and report["content_b64"] == base64.b64encode(encoded).decode("ascii"):
            return {
                "status": "confirmed" if value else "refuted",
                "validated_seq": report["validated_seq"],
                "can_execute": False,
            }
    return unknown
