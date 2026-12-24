"""Bounded long polling: a read may wait for new data instead of the client asking again and again.

A waiting request keeps its database transaction (plain reads, no row lock, READ COMMITTED, so each check sees
new commits) and one of the process's request slots. Both are scarce, hence the bounds: at most
AIS_LONG_POLL_WAITERS waiters per process (default 4), at most MAX_WAIT seconds each, one check every
POLL seconds. When every waiter slot is taken the read answers at once, as without `wait`: never an error.
No callback to client URLs (webhooks) is made, so the server never sends requests to addresses chosen by a
tenant.
"""

import os
import threading
import time
from collections.abc import Callable

MAX_WAIT = 10  # Under the SDKs' default 15 s HTTP timeout.
POLL = 0.5
WAITERS = threading.BoundedSemaphore(max(1, int(os.getenv("AIS_LONG_POLL_WAITERS", "4"))))


def until(ready: Callable[[], bool], seconds: int) -> bool:
    """Call `ready` until it returns true or `seconds` pass. True when the data is there."""
    if seconds <= 0:
        return False
    if ready():
        return True
    if not WAITERS.acquire(blocking=False):
        return False
    try:
        deadline = time.monotonic() + min(seconds, MAX_WAIT)
        while time.monotonic() < deadline:
            time.sleep(POLL)
            if ready():
                return True
        return False
    finally:
        WAITERS.release()
