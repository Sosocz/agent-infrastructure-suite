"""Versioned receipt. This fingerprint compares data, it does not sign it."""

import json
from datetime import UTC
from enum import StrEnum
from hashlib import sha256

from fastapi import HTTPException
from typing_extensions import TypedDict

from backend.canonical import utf8_digest
from backend.engines import ENGINE_VERSION, LEGACY_VERSION


class State(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


def state(body):
    return State.CLOSED if "closed_at" in body else State.OPEN


def require_open(body):
    if state(body) != State.OPEN:
        raise HTTPException(409, "job_closed")


class Replay(TypedDict):
    rules_version: str
    event_count: int
    digest: str
    matches: bool
    # Which part diverged. A digest-only difference with identical snapshot and decision means the
    # seal was computed with an earlier fingerprint format, not that the decision changed.
    snapshot_matches: bool
    decision_matches: bool
    digest_matches: bool


def version(body):
    current = ENGINE_VERSION if body.get("policy", 1) >= 3 else LEGACY_VERSION
    return "missions/" + str(body.get("policy", 1)) + "+" + current


def fingerprint(job, rows, projection, decision):
    """Use only canonical internal JSON values. Timestamps are represented in UTC."""
    digest = sha256()

    def feed(value):
        line = json.dumps(
            value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
        )
        digest.update(line.encode("utf-8") + b"\n")

    body = job["body"]
    feed(
        [
            version(body),
            job["id"],
            job["created_at"].astimezone(UTC).isoformat(),
            body["closed_at"],
            body["items"],
            body.get("contract"),
            body.get("limit_micros"),
        ]
    )
    if "critical" in body:
        feed(["critical", body["critical"]])
    if body.get("policy", 1) >= 3:
        feed([body["scope"], body["expected_sources"], body["managed_by"]])
    for row in rows:
        feed([row["ordinal"], row["source"], row["role"], row["id"], row["body"]])
    feed([projection, decision])
    return {"rules_version": version(body), "event_count": len(rows), "digest": digest.hexdigest()}


def review_target(job, rows):
    """Review covers the current set of successful outputs and the immutable rules."""
    body = job["body"]
    outputs = sorted(
        {
            (i["item"], i.get("format") or "unknown", i["sha256"])
            for row in rows
            if row["role"] == "observer"
            for i in row["body"]["data"]["items"]
            if i["status"] == "success"
        }
    )
    value = [version(body), job["id"], body.get("scope"), body.get("contract"), outputs]
    return utf8_digest(value)
