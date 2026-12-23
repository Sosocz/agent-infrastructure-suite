"""Fetch content by digest from several untrusted replicas.

The digest comes from a trusted place (a federation statement, a Signal fact, a certificate), so
any replica may serve the bytes: a wrong copy is discarded and the next replica is asked. When
an answer is slow, a second request starts instead of waiting (hedging, Dean and Barroso, "The
Tail at Scale", 2013). It trades a few duplicate downloads for a shorter tail.
"""

import re
from collections.abc import Callable
from hashlib import sha256
from queue import Empty, Queue
from threading import Thread
from time import monotonic
from typing import Any

HEX = re.compile(r"[0-9a-f]{64}")


class NoValidReplica(LookupError):
    """Carries what each replica did, without the content it returned."""

    def __init__(self, attempts):
        super().__init__("no_replica_returned_the_expected_content")
        self.attempts = attempts


def fetch(
    digest: str,
    replicas: dict[str, Callable[[], bytes]],
    *,
    hedge_seconds: float = 0.05,
    timeout_seconds: float = 30,
) -> tuple[bytes, dict[str, Any]]:
    """First bytes matching `digest`. Replicas are asked in the given order of preference.

    A replica is a function returning bytes, with its own transport timeout. Calls that lost
    the race are abandoned, not interrupted: their threads end with their transport.
    """
    if not HEX.fullmatch(digest) or not replicas:
        raise ValueError("digest_and_replicas_required")
    answers: Queue = Queue()
    waiting, attempts = list(replicas), {}

    def ask(name):
        try:
            answers.put((name, replicas[name](), None))
        except Exception as exc:  # noqa: BLE001 - any failure means: ask the next one
            answers.put((name, None, type(exc).__name__))

    def start():
        name = waiting.pop(0)
        attempts[name] = "pending"
        Thread(target=ask, args=(name,), daemon=True).start()

    deadline = monotonic() + timeout_seconds
    start()
    while "pending" in attempts.values():
        left = deadline - monotonic()
        if left <= 0:
            break
        try:
            name, data, error = answers.get(timeout=min(left, hedge_seconds) if waiting else left)
        except Empty:
            if waiting:
                start()
            continue
        if error is None and isinstance(data, bytes) and sha256(data).hexdigest() == digest:
            attempts[name] = "served"
            return data, {"replica": name, "attempts": attempts}
        attempts[name] = error or "wrong_content"
        if waiting:
            start()
    raise NoValidReplica(attempts)
