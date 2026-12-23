"""Host-authorized cross-domain A2A Agent Card discovery (0.3 and 1.0).

Only the configured origin is contacted. The result is a bounded projection
of advertised metadata, with explicit endpoint-origin restrictions and optional
byte digest pin. It does not authenticate an agent's claims or invoke it.
"""

from __future__ import annotations

import base64
import hmac
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256

import httpx

from . import APIError

WELL_KNOWN = "/.well-known/agent-card.json"
SUPPORTED_BINDINGS = ("JSONRPC", "HTTP+JSON", "GRPC")
SUPPORTED_VERSION = re.compile(r"(?:0\.3|1\.0)(?:\.\d+)?")
HEX = re.compile("[a-f0-9]{64}")


class DiscoveryError(ValueError):
    """A stable reason code that never contains raw card content or HTTP credentials."""


def _url(value, *, loopback=False, origin=False):
    try:
        address = httpx.URL(value)
    except (TypeError, httpx.InvalidURL) as exc:
        raise DiscoveryError("invalid_address") from exc
    local = address.host in {"127.0.0.1", "::1"}
    if (
        not address.is_absolute_url
        or address.userinfo
        or address.query
        or address.fragment
        or not (address.scheme == "https" or (loopback and local and address.scheme == "http"))
        or (origin and address.path not in ("", "/"))
    ):
        raise DiscoveryError("invalid_origin" if origin else "invalid_endpoint")
    return address


def _origin(address):
    return (
        address.scheme,
        address.raw_host,
        address.port or (443 if address.scheme == "https" else 80),
    )


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DiscoveryError("duplicate_card_field")
        result[key] = value
    return result


def _invalid_constant(_):
    raise DiscoveryError("invalid_card_number")


def _text(value, limit=128):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > limit
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise DiscoveryError("invalid_card_field")
    return value


def _array(value, limit):
    if not isinstance(value, list) or len(value) > limit:
        raise DiscoveryError("invalid_card_array")
    return value


def _fetch(address, timeout, max_bytes, transport):
    deadline = time.monotonic() + timeout
    body = bytearray()
    try:
        with (
            httpx.Client(
                timeout=timeout, trust_env=False, follow_redirects=False, transport=transport
            ) as client,
            client.stream(
                "GET",
                address.copy_with(path=WELL_KNOWN),
                headers={
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                    "Cache-Control": "no-cache",
                },
            ) as response,
        ):
            if response.status_code != 200:
                raise DiscoveryError("card_unavailable")
            media = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if media not in {"application/json", "application/a2a+json"}:
                raise DiscoveryError("invalid_card_media")
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise DiscoveryError("unsupported_card_encoding")
            if response.headers.get("content-range") is not None:
                raise DiscoveryError("partial_card")
            declared = response.headers.get("content-length")
            if declared is not None and (
                not declared.isascii()
                or not declared.isdecimal()
                or len(declared) > 20
                or int(declared) > max_bytes
            ):
                raise DiscoveryError("card_too_large")
            for chunk in response.iter_bytes():
                if len(body) + len(chunk) > max_bytes:
                    raise DiscoveryError("card_too_large")
                if time.monotonic() > deadline:
                    raise DiscoveryError("card_timeout")
                body.extend(chunk)
            if time.monotonic() > deadline:
                raise DiscoveryError("card_timeout")
            if declared is not None and len(body) != int(declared):
                raise DiscoveryError("partial_card")
    except httpx.HTTPError as exc:
        raise DiscoveryError("card_transport_error") from exc
    return bytes(body)


def discover_agent(
    origin: str,
    *,
    skill_id: str | None = None,
    expected_sha256: str | None = None,
    allowed_endpoint_origins: tuple[str, ...] = (),
    bindings: tuple[str, ...] = SUPPORTED_BINDINGS,
    max_bytes: int = 512 * 1024,
    timeout_seconds: float = 10,
    allow_loopback_http: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """Resolve the current Agent Card using only explicitly configured local trust inputs."""
    address = _url(origin, loopback=allow_loopback_http, origin=True)
    allowed = {_origin(address)}
    for endpoint_origin in allowed_endpoint_origins:
        allowed.add(_origin(_url(endpoint_origin, loopback=allow_loopback_http, origin=True)))
    if expected_sha256 is not None and (
        not isinstance(expected_sha256, str) or not HEX.fullmatch(expected_sha256)
    ):
        raise DiscoveryError("invalid_digest_pin")
    if type(max_bytes) is not int or not 1 <= max_bytes <= 4 * 1024**2:
        raise DiscoveryError("invalid_card_limit")
    if not 0 < timeout_seconds <= 60:
        raise DiscoveryError("invalid_timeout")
    if skill_id is not None:
        _text(skill_id)
    raw = _fetch(address, timeout_seconds, max_bytes, transport)
    return _project_card(
        raw, address, allowed, skill_id, expected_sha256, bindings, allow_loopback_http
    )


def _project_card(raw, address, allowed, skill_id, expected_sha256, bindings, allow_loopback_http):
    checksum = sha256(raw).hexdigest()
    if expected_sha256 is not None and not hmac.compare_digest(checksum, expected_sha256):
        raise DiscoveryError("card_digest_changed")
    try:
        card = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_invalid_constant
        )
    except DiscoveryError:
        raise
    except (ValueError, RecursionError) as exc:
        raise DiscoveryError("invalid_card_json") from exc
    if not isinstance(card, dict):
        raise DiscoveryError("invalid_card_json")
    name = _text(card.get("name"), 256)
    skills = []
    seen_skills = set()
    for skill in _array(card.get("skills"), 256):
        if not isinstance(skill, dict):
            raise DiscoveryError("invalid_card_skill")
        ident = _text(skill.get("id"))
        if ident in seen_skills:
            raise DiscoveryError("duplicate_skill")
        seen_skills.add(ident)
        # Deliberately omit descriptions, examples, arbitrary extension fields
        # and security values from the directory output.
        skills.append(ident)
    if not skills:
        raise DiscoveryError("invalid_card_skill")

    if "supportedInterfaces" in card:
        candidates = _array(card["supportedInterfaces"], 32)
    else:
        # A2A 0.3 declares a preferred URL/transport, then additional interfaces.
        version = _text(card.get("protocolVersion"))
        candidates = [
            {
                "url": card.get("url"),
                "protocolBinding": card.get("preferredTransport", "JSONRPC"),
                "protocolVersion": version,
            }
        ]
        for extra in _array(card.get("additionalInterfaces", []), 31):
            if not isinstance(extra, dict):
                raise DiscoveryError("invalid_card_interface")
            candidates.append(
                {
                    "url": extra.get("url"),
                    "protocolBinding": extra.get("transport"),
                    "protocolVersion": version,
                }
            )
    interfaces = []
    excluded = 0
    seen = set()
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise DiscoveryError("invalid_card_interface")
        protocol = _text(candidate.get("protocolBinding"))
        version = _text(candidate.get("protocolVersion"))
        if protocol not in bindings or not SUPPORTED_VERSION.fullmatch(version):
            excluded += 1
            continue
        try:
            endpoint = _url(candidate.get("url"), loopback=allow_loopback_http)
        except DiscoveryError:
            excluded += 1
            continue
        if _origin(endpoint) not in allowed:
            excluded += 1
            continue
        key = str(endpoint), protocol, version
        if key not in seen:
            seen.add(key)
            interfaces.append(
                {"url": str(endpoint), "binding": protocol, "protocol_version": version}
            )
    status = "advertised"
    if skill_id is not None and skill_id not in seen_skills:
        status = "skill_not_declared"
    elif not interfaces:
        status = "no_eligible_interface"
    return {
        "status": status,
        "origin": str(address).rstrip("/"),
        "name": name,
        "skills": skills,
        "interfaces": interfaces,
        "excluded_interfaces": excluded,
        "card_sha256": checksum,
        "card_bytes": len(raw),
        "observed_at": datetime.now(UTC).isoformat(),
        "integrity": "pinned_digest"
        if expected_sha256 is not None
        else ("tls_origin" if address.scheme == "https" else "loopback_test"),
        "signature_status": "unverified" if card.get("signatures") else "absent",
        "authentication_declared": bool(
            card.get("securitySchemes") or card.get("security") or card.get("securityRequirements")
        ),
        "metadata_trusted": False,
        "cache_ttl_seconds": 0,
        "can_execute": False,
    }


def resolve_cached_agent(
    client,
    artifact_id: str,
    *,
    feed: str,
    fact: str,
    origin: str,
    skill_id: str | None = None,
    expected_sha256: str | None = None,
    federation_subject: str | None = None,
    allowed_endpoint_origins: tuple[str, ...] = (),
    bindings: tuple[str, ...] = SUPPORTED_BINDINGS,
) -> dict:
    """Project a consented card artifact after live cache authority/freshness checks.

    The operator binds the feed/fact to the expected domain. The publisher's
    claim that the bytes came from that domain remains a declared observation.
    No request is sent to the advertised agent.
    """
    address = _url(origin, origin=True)
    allowed = {_origin(address)}
    for endpoint_origin in allowed_endpoint_origins:
        allowed.add(_origin(_url(endpoint_origin, origin=True)))
    if expected_sha256 is not None and (
        not isinstance(expected_sha256, str) or not HEX.fullmatch(expected_sha256)
    ):
        raise DiscoveryError("invalid_digest_pin")
    if skill_id is not None:
        _text(skill_id)
    try:
        receipt = client.cached_artifact(artifact_id)
    except (APIError, httpx.TransportError) as exc:
        raise DiscoveryError("card_cache_unavailable") from exc
    if receipt["feed"] != feed or receipt["fact"] != fact:
        raise DiscoveryError("card_cache_scope_mismatch")
    encoded = receipt["content_b64"]
    if not isinstance(encoded, str) or len(encoded) > 349528:
        raise DiscoveryError("invalid_cached_card")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as exc:
        raise DiscoveryError("invalid_cached_card") from exc
    if len(raw) > 262144 or sha256(raw).hexdigest() != receipt["artifact_sha256"]:
        raise DiscoveryError("invalid_cached_card")
    result = _project_card(raw, address, allowed, skill_id, expected_sha256, bindings, False)
    if federation_subject is not None:
        try:
            verdict = client.federation.resolve(federation_subject)
        except (APIError, httpx.TransportError) as exc:
            raise DiscoveryError("card_federation_unavailable") from exc
        if verdict["status"] != "agreed":
            raise DiscoveryError("card_federation_no_agreement")
        if verdict["content_sha256"] != result["card_sha256"]:
            raise DiscoveryError("card_federation_digest_mismatch")
        result["federation"] = {
            "subject": verdict["subject"],
            "evaluated_at_us": verdict["evaluated_at_us"],
            "valid_until_us": verdict["valid_until_us"],
        }
    return result | {
        "integrity": "signal_bound_cache",
        "pin_verified": expected_sha256 is not None,
        "source_publisher": receipt["publisher"],
        "validated_seq": receipt["validated_seq"],
        "validated_at": receipt["validated_at"],
    }


def resolve_agents(
    origins: list[str],
    *,
    skill_id: str,
    pins: dict[str, str] | None = None,
    workers: int = 8,
    timeout_seconds: float = 10,
    transport: httpx.BaseTransport | None = None,
) -> list[dict]:
    """Query a host-configured federation concurrently, with one result per distinct origin."""
    if type(workers) is not int or not 1 <= workers <= 32:
        raise DiscoveryError("invalid_worker_limit")
    _text(skill_id)
    sources = list(dict.fromkeys(origins))

    def resolve(origin):
        try:
            address = _url(origin, origin=True)
        except DiscoveryError as error:
            return {
                "status": "unavailable",
                "origin": None,
                "reason": str(error),
                "cache_ttl_seconds": 0,
                "can_execute": False,
            }
        try:
            return discover_agent(
                origin,
                skill_id=skill_id,
                expected_sha256=(pins or {}).get(origin),
                timeout_seconds=timeout_seconds,
                transport=transport,
            )
        except DiscoveryError as error:
            # Source addresses are local operator configuration, never fetched card URLs.
            return {
                "status": "unavailable",
                "origin": str(address).rstrip("/"),
                "reason": str(error),
                "cache_ttl_seconds": 0,
                "can_execute": False,
            }

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(resolve, sources))
