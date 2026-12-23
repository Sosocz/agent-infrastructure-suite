"""Host-configured HTTP observations, journaled through Signal.

The URL and any request credentials are supplied by the local operator. The
backend receives a digest and observation metadata, never the response bytes,
URL, validators or credentials. A strong ETag is only as trustworthy as its
origin. The connector does not execute content or follow redirects.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import httpx

from . import APIError
from ._checkpoint import atomic_save, locked

FORMAT = "ais_http_observation_v1"
UNKNOWN = sha256(b"ais_http_observation_unknown_v1").hexdigest()
STRONG_ETAG = re.compile(r'"[!#-~]{0,510}"')
HEX = re.compile("[a-f0-9]{64}")
FIXED_HEADERS = {
    "accept-encoding",
    "cache-control",
    "host",
    "range",
    "if-range",
    "if-none-match",
    "if-modified-since",
    "if-match",
    "if-unmodified-since",
}


def strong_etag(value: str | None) -> str | None:
    return value if value is not None and STRONG_ETAG.fullmatch(value) else None


class WebMonitor:
    def __init__(
        self,
        publisher,
        *,
        feed: str,
        fact: str,
        url: str,
        state_path: str | os.PathLike,
        headers: dict[str, str] | None = None,
        ttl_seconds: int = 60,
        max_bytes: int = 2 * 1024**2,
        timeout_seconds: float = 10,
        allow_loopback_http: bool = False,
        transport: httpx.BaseTransport | None = None,
    ):
        address = httpx.URL(url)
        loopback = address.host in {"127.0.0.1", "::1"}
        if (
            not address.is_absolute_url
            or address.userinfo
            or address.fragment
            or not (
                address.scheme == "https"
                or (allow_loopback_http and loopback and address.scheme == "http")
            )
        ):
            raise ValueError("fixed HTTPS source required; opt in for loopback HTTP")
        if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 10**12:
            raise ValueError("invalid TTL")
        if type(max_bytes) is not int or not 1 <= max_bytes <= 16 * 1024**2:
            raise ValueError("invalid body limit")
        if not 0 < timeout_seconds <= 60:
            raise ValueError("invalid timeout")
        request_headers = {k.lower(): v for k, v in (headers or {}).items()}
        if FIXED_HEADERS.intersection(request_headers):
            raise ValueError("reserved HTTP observation header")
        request_headers.update({"accept-encoding": "identity", "cache-control": "no-cache"})
        request_headers.setdefault("accept", "*/*")
        request_headers.setdefault("user-agent", "AIS-WebMonitor/1")
        self.publisher, self.feed, self.fact = publisher, feed, fact
        self.url, self.headers = address, request_headers
        self.path = Path(state_path)
        self.ttl, self.max_bytes, self.timeout = ttl_seconds, max_bytes, timeout_seconds
        self.transport = transport
        # Bind the checkpoint to the whole fixed request without writing URL or credentials.
        config = [FORMAT, feed, fact, str(address), request_headers, ttl_seconds, max_bytes]
        self.scope = sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()

    def _load(self) -> dict:
        if not self.path.exists():
            return {
                "format": FORMAT,
                "scope": self.scope,
                "version": None,
                "digest": None,
                "etag": None,
                "pending": None,
            }
        state = json.loads(self.path.read_text(encoding="utf-8"))
        if state.get("format") != FORMAT or state.get("scope") != self.scope:
            raise ValueError("checkpoint belongs to another HTTP observation configuration")
        digest, etag = state["digest"], state["etag"]
        if digest is not None and not HEX.fullmatch(digest):
            raise ValueError("invalid checkpoint digest")
        if etag is not None and (digest is None or strong_etag(etag) is None):
            raise ValueError("invalid checkpoint validator")
        pending = state["pending"]
        if pending is not None:
            publication = pending["publication"]
            if (
                publication["fact"] != self.fact
                or publication["previous_version"] != state["version"]
                or publication["version"]
                != (pending["digest"] or UNKNOWN) + "." + publication["event_id"]
            ):
                raise ValueError("invalid pending observation")
        return state

    def _fetch(self, state: dict) -> dict:
        deadline = time.monotonic() + self.timeout
        previous = state["etag"]
        received = 0
        status = None
        try:
            with httpx.Client(
                timeout=self.timeout,
                trust_env=False,
                follow_redirects=False,
                transport=self.transport,
            ) as client:
                # If an intermediary replies with an ambiguous (weak or missing) validator,
                # make one unconditional GET. Never infer byte equality from a weak ETag.
                for conditional in (True, False) if previous else (False,):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    headers = dict(self.headers)
                    if conditional:
                        headers["if-none-match"] = previous
                    # A second request must not incorporate cookies set by the first response.
                    client.cookies.clear()
                    with client.stream(
                        "GET", self.url, headers=headers, timeout=remaining
                    ) as reply:
                        status = reply.status_code
                        etag = strong_etag(reply.headers.get("etag"))
                        reusable = (
                            "no-store" not in reply.headers.get("cache-control", "").lower()
                            and "*"
                            not in {v.strip() for v in reply.headers.get("vary", "").split(",")}
                            and reply.headers.get("content-encoding", "identity").lower()
                            == "identity"
                        )
                        if time.monotonic() > deadline:
                            break
                        if conditional and status == 304:
                            if etag == previous and reusable:
                                return {
                                    "digest": state["digest"],
                                    "etag": previous,
                                    "validation": "strong_etag",
                                    "http_status": status,
                                    "body_bytes": received,
                                }
                            continue
                        if status != 200 or reply.headers.get("content-range") is not None:
                            break
                        if reply.headers.get("content-encoding", "identity").lower() != "identity":
                            break
                        declared = reply.headers.get("content-length")
                        if declared is not None and (
                            not declared.isdecimal() or int(declared) > self.max_bytes
                        ):
                            break
                        checksum = sha256()
                        # Do not coalesce chunks: a trickle of bytes must still be checked
                        # against the elapsed-time bound after each received chunk.
                        for chunk in reply.iter_bytes():
                            received += len(chunk)
                            if received > self.max_bytes or time.monotonic() > deadline:
                                raise ValueError("response exceeds observation bounds")
                            checksum.update(chunk)
                        if declared is not None and received != int(declared):
                            break
                        if time.monotonic() > deadline:
                            break
                        return {
                            "digest": checksum.hexdigest(),
                            "etag": etag if reusable else None,
                            "validation": "full",
                            "http_status": status,
                            "body_bytes": received,
                        }
        except (httpx.HTTPError, ValueError):
            # Error details may contain a private URL or credential.
            pass
        return {
            "digest": None,
            "etag": None,
            "validation": "unknown",
            "http_status": status,
            "body_bytes": received,
        }

    def poll(self) -> dict:
        """Publish one observation or resend the exact saved pending event after interruption."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with locked(self.path):
            state = self._load()
            pending = state["pending"]
            recovered = pending is not None
            if pending is None:
                pending = self._fetch(state)
                event = uuid4().hex
                valid = pending["digest"] is not None
                pending["publication"] = {
                    "event_id": event,
                    "fact": self.fact,
                    "previous_version": state["version"],
                    "version": (pending["digest"] or UNKNOWN) + "." + event,
                    "observed_at": datetime.now(UTC).isoformat(),
                    "ttl_seconds": self.ttl,
                    "present": valid,
                    "coverage_complete": False,
                    "invalidated": not valid,
                }
                state["pending"] = pending
                atomic_save(self.path, state)
            publication = pending["publication"]
            try:
                receipt = self.publisher.signal.publish(self.feed, publication)
            except APIError as error:
                # The event remains pending even on a permanent conflict. The operator
                # must reconcile the previous version rather than silently overwrite it.
                return {
                    "status": "blocked"
                    if 400 <= error.status < 500 and error.status != 429
                    else "pending",
                    "signal_status": error.status,
                    "can_execute": False,
                }
            except httpx.TransportError:
                # A timeout may happen after commit. Keep the immutable event for retry.
                return {"status": "pending", "can_execute": False}
            if (receipt["event_id"], receipt["version"]) != (
                publication["event_id"],
                publication["version"],
            ):
                raise ValueError("unexpected Signal receipt")
            state.update(
                version=publication["version"],
                digest=pending["digest"],
                etag=pending["etag"],
                pending=None,
            )
            atomic_save(self.path, state)
            return {
                "status": "published",
                "seq": receipt["seq"],
                "version": state["version"],
                "digest": pending["digest"],
                "validation": pending["validation"],
                "http_status": pending["http_status"],
                "body_bytes": pending["body_bytes"],
                "observed_at": publication["observed_at"],
                "ttl_seconds": self.ttl,
                "recovered_pending": recovered,
                "can_execute": False,
            }
