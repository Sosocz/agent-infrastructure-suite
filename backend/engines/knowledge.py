"""Validity decisions use UTC instants. Optional decay is explanatory only."""

from datetime import UTC, datetime, timedelta
from math import isfinite


def status(
    verified_at: datetime,
    now: datetime,
    ttl_seconds: int,
    *,
    invalidated: bool = False,
    source_changed: bool = False,
    half_life_seconds: float | None = None,
) -> dict:
    if (
        verified_at.utcoffset() is None
        or now.utcoffset() is None
        or type(ttl_seconds) is not int
        or not 1 <= ttl_seconds <= 10**12
        or type(invalidated) is not bool
        or type(source_changed) is not bool
    ):
        raise ValueError("invalid_clock_or_policy")
    age = now.astimezone(UTC) - verified_at.astimezone(UTC)
    if invalidated:
        state = "invalidated"
    elif age < timedelta():
        state = "future"
    elif age >= timedelta(seconds=ttl_seconds):
        state = "expired"
    elif source_changed:
        state = "revalidate"
    else:
        state = "valid"
    score = None
    if half_life_seconds is not None:
        if (
            type(half_life_seconds) not in (int, float)
            or not isfinite(half_life_seconds)
            or half_life_seconds <= 0
        ):
            raise ValueError("invalid_half_life")
        if age >= timedelta():
            score = 2.0 ** (-age.total_seconds() / half_life_seconds)
    return {
        "status": state,
        "usable": state == "valid",
        "age_seconds": age.total_seconds(),
        "freshness": score,
    }


def as_of(events, known_at, valid_at, ttl_seconds, *, version=None, half_life_seconds=None):
    """Last recorded assertion covering the requested instant, with half-open intervals."""
    if known_at.utcoffset() is None or valid_at.utcoffset() is None:
        raise ValueError("naive_clock")
    for event in reversed(events):
        recorded = datetime.fromisoformat(event["at"])
        start = datetime.fromisoformat(event.get("valid_from", event["at"]))
        end = event.get("valid_until")
        if (
            recorded > known_at
            or start > valid_at
            or (end and valid_at >= datetime.fromisoformat(end))
        ):
            continue
        result = status(
            start,
            valid_at,
            ttl_seconds,
            invalidated=event["action"] == "invalidated" or event.get("invalidated", False),
            source_changed=version is not None and version != event["version"],
            half_life_seconds=half_life_seconds,
        )
        return {
            **result,
            "version": event["version"],
            "recorded_at": event["at"],
            "valid_from": start.isoformat(),
            "valid_until": end,
        }
    return {"status": "unknown", "usable": False, "version": None}
