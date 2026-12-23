"""Consumer side of Signal: resume on a persistent cursor and revise conclusions.

State is saved locally before the server cursor is acknowledged. A crash between the two
redelivers the same events, which are skipped by sequence number: at-least-once delivery,
exactly-once application.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ._checkpoint import atomic_save, locked

Data = dict[str, Any]


def dependencies(claims: Data) -> set[str]:
    refs = set()
    for claim in claims.values():
        for group in claim["supports"]:
            refs.update(group)
        refs.update(claim.get("excludes", []))
    return refs - set(claims)


class SignalFollower:
    def __init__(self, client, feed: str, claims: Data, state_path: str | os.PathLike):
        self.client, self.feed, self.claims = client, feed, claims
        self.path = Path(state_path)
        self.deps = dependencies(claims)

    def load(self) -> Data:
        if self.path.exists():
            state = json.loads(self.path.read_text(encoding="utf-8"))
            if state["feed"] != self.feed:
                raise ValueError("state belongs to another feed")
            return state
        return {"feed": self.feed, "applied": 0, "conclusions": None, "revisions": []}

    def save(self, state: Data) -> None:
        atomic_save(self.path, state)

    def sync(self, *, crash_before_ack: bool = False) -> Data:
        """Apply all pending changes. Returns the conclusions revised by this call."""
        with locked(self.path):
            return self._sync(crash_before_ack=crash_before_ack)

    def _sync(self, *, crash_before_ack: bool) -> Data:
        state = self.load()
        # Freshness can change while the feed is idle. Evaluate once per sync
        # even when every pending event was already applied before a crash.
        relevant = True
        delivered = duplicates = 0
        while True:
            page = self.client.signal.changes(self.feed)
            # Rebuild a missing or older checkpoint from the acknowledged
            # prefix before applying this page. Recheck reads the full prefix.
            state["applied"] = max(state["applied"], page["cursor"])
            for event in page["events"]:
                delivered += 1
                if event["seq"] <= state["applied"]:
                    duplicates += 1
                    continue
                relevant |= event["kind"] == "fact" and event["fact"] in self.deps
                state["applied"] = event["seq"]
            revised = {}
            if relevant:
                report = self.client.signal.recheck(self.feed, self.claims, at_seq=state["applied"])
                before = state["conclusions"] or {}
                revised = {
                    k: [before.get(k), v] for k, v in report["claims"].items() if before.get(k) != v
                }
                if state["conclusions"] is not None and revised:
                    state["revisions"].append({"seq": state["applied"], "changes": revised})
                state["conclusions"] = report["claims"]
                relevant = False
            self.save(state)
            if crash_before_ack:
                raise ConnectionError("simulated crash before acknowledgement")
            if state["applied"] > page["cursor"]:
                self.client.signal.ack(self.feed, state["applied"])
            if not page["has_more"]:
                break
        return {
            "applied": state["applied"],
            "conclusions": state["conclusions"],
            "revisions": len(state["revisions"]),
            "delivered": delivered,
            "duplicates_skipped": duplicates,
        }
