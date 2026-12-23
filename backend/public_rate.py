"""Bound account attempts before parsing credentials or running scrypt."""

import os
from hashlib import sha256

from sqlalchemy import text
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from backend.core import engine

PATHS = {"/v1/account/" + op for op in ("signup", "login", "verify-email", "password")}
MAX_BYTES = 16 * 1024


def window(conn):
    return conn.scalar(text("SELECT floor(extract(epoch from clock_timestamp()) / 10)::bigint"))


def admit(peer, peer_limit, shared_limit):
    # Bounded cardinality. NAT, reverse proxies and hash collisions can share a bucket.
    bucket = int.from_bytes(sha256(peer.encode()).digest()[:2], "big")
    with engine.begin() as conn:
        current = window(conn)
        for subject, cap in ((bucket, peer_limit), (-1, shared_limit)):
            row = conn.execute(
                text("""
                INSERT INTO public_rate AS r(bucket,window_start,requests)
                VALUES(:subject,:current,1)
                ON CONFLICT(bucket) DO UPDATE SET
                  window_start=greatest(r.window_start,excluded.window_start),
                  requests=CASE WHEN r.window_start<excluded.window_start THEN 1 ELSE r.requests+1 END
                WHERE r.window_start<excluded.window_start OR r.requests<:cap
                RETURNING requests
            """),
                {"subject": subject, "current": current, "cap": cap},
            ).scalar_one_or_none()
            if row is None:
                return False
    return True


async def check(request):
    try:
        limits = (
            int(os.getenv("AIS_AUTH_PEER_PER_10S", "64")),
            int(os.getenv("AIS_AUTH_TOTAL_PER_10S", "128")),
        )
        if any(not 1 <= v <= 1_000_000 for v in limits):
            raise ValueError
    except ValueError:
        return JSONResponse({"detail": "invalid_auth_rate_configuration"}, 503)
    # ASGI peer only. Uvicorn has already replaced it with X-Forwarded-For when, and only when, the
    # connection comes from FORWARDED_ALLOW_IPS (default 127.0.0.1,::1). Never parse the header here.
    peer = request.client.host if request.client else "unknown"
    if not await run_in_threadpool(admit, peer, *limits):
        return JSONResponse({"detail": "auth_rate_limited"}, 429, headers={"Retry-After": "10"})
    return None
