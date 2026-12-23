"""Exhaustive check of recovery strategies for one external effect.

Every interleaving is explored: worker crash or timeout, request delayed, dropped or delivered late, response lost,
idempotency key forgotten by the destination. The question is not how often a duplicate happens but whether one is
reachable, and by which shortest history.

  replay          no record before the call, call again after a crash (at-least-once resume)
  record_unknown  intent recorded first, any doubt ends as "unknown"
  key             replay with one idempotency key, the destination may forget it after its retention period
  key_forever     same, the destination never forgets
  lookup          intent, then authoritative read, call again if absent
  expiring        intent with a deadline enforced by the destination. After a doubt, wait until the destination's own
                  clock has passed the deadline, read, and call again only if absent
"""

import json
import sys
from collections import deque

STRATEGIES = ("replay", "record_unknown", "key", "key_forever", "lookup", "expiring")
CAP = 3  # effects are counted up to this value


def moves(s, strategy):
    """State: pc, ledger, requests in flight, effects applied, key known, window open, attempts left."""
    pc, ledger, flight, applied, known, open_, left = s
    keyed = strategy in ("key", "key_forever")
    # The network and the destination act at any time, also after the worker stopped.
    if flight:
        yield "request dropped", (pc, ledger, flight - 1, applied, known, open_, left)
        hit = applied if keyed and known else min(CAP, applied + 1)
        yield "request applied, response lost", (pc, ledger, flight - 1, hit, True, open_, left)
        if pc == "wait":
            yield (
                "request applied, response received",
                ("ack", ledger, flight - 1, hit, True, open_, left),
            )
    if strategy == "key" and known and not flight:
        yield "key retention ends", (pc, ledger, flight, applied, False, open_, left)
    if strategy == "expiring" and open_:
        yield "deadline passes, late requests refused", (pc, ledger, 0, applied, known, False, left)
    if pc in ("done", "unknown"):
        return
    if pc != "start":
        yield "crash or timeout", ("start", ledger, flight, applied, known, open_, left)
    if pc == "start":
        if ledger in ("done", "unknown"):
            yield f"stop {ledger}", (ledger, ledger, flight, applied, known, open_, left)
        elif ledger == "empty":
            mark = "empty" if strategy == "replay" else "intent"
            yield "begin", ("send", mark, flight, applied, known, open_, left)
        elif strategy == "record_unknown":
            yield "record unknown", (pc, "unknown", flight, applied, known, open_, left)
        elif keyed:
            yield "retry same key", ("send", ledger, flight, applied, known, open_, left)
        elif strategy == "lookup" or not open_:
            if applied:
                yield "read: present", (pc, "done", flight, applied, known, open_, left)
            else:
                yield "read: absent", ("send", ledger, flight, applied, known, open_, left)
    elif pc == "send" and left:
        yield "send", ("wait", ledger, flight + 1, applied, known, True, left - 1)
    elif pc == "ack":
        yield "record done", ("start", "done", flight, applied, known, open_, left)


def explore(strategy, attempts=3):
    if strategy not in STRATEGIES or not 1 <= attempts <= 5:
        raise ValueError("invalid_request")
    start = ("start", "empty", 0, 0, False, False, attempts)
    parent, queue = {start: None}, deque([start])
    successors = {}
    while queue:
        state = queue.popleft()
        successors[state] = list(moves(state, strategy))
        for name, after in successors[state]:
            if after not in parent:
                parent[after] = (state, name)
                queue.append(after)

    def trace(test):
        state = next(
            (s for s in parent if test(s)), None
        )  # insertion order is breadth-first: shortest
        steps = []
        while state is not None and parent[state]:
            state, name = parent[state]
            steps.append(name)
        return steps[::-1]

    return {
        "strategy": strategy,
        "states": len(parent),
        "max_effects": max(s[3] for s in parent),
        "duplicate_history": trace(lambda s: s[3] > 1),
        "false_done": any(s[0] == "done" and not s[3] for s in parent),
        "can_end_unknown": any(s[0] == "unknown" for s in parent),
        "can_end_done": any(s[0] == "done" for s in parent),
    }


def run(payload):
    return explore(payload["strategy"], payload.get("attempts", 3)) | {
        "assumptions": [
            "worker_ledger_is_durable",
            "destination_applies_each_delivered_request_atomically",
            "lookup_is_authoritative_and_not_stale",
            "expiring_requires_a_destination_that_enforces_the_deadline_with_its_own_clock",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
