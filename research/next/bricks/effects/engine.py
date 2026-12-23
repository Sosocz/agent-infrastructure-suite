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
  versioned       read the destination first (effects and version in one snapshot), then write "only if the version is
                  still v". After any doubt, read again: present means done, absent means write again at the version just
                  read. Needs no clock and no memory of keys. Another writer may move the version at any time

`stale` makes every read return any past snapshot. The reason why `versioned` survives it: a snapshot that misses the
effect is older than the effect, so its version is outdated and the new write is refused. The cost is only a retry.

A destination that offers a blind write and nothing else (no key, no condition, no read, no deadline) cannot be made
exact by any client: after a lost response, "applied" and "not applied" look the same, so retrying may duplicate and
stopping may lose. `record_unknown` is then the only honest choice.
"""

import json
import sys
from collections import deque

STRATEGIES = ("replay", "record_unknown", "key", "key_forever", "lookup", "expiring", "versioned")
CAP = 3  # effects are counted up to this value
OTHERS = 1  # writes by somebody else on the same resource


def moves(s, strategy, stale):
    """State: pc, ledger, versions carried by the requests in flight, effects applied, version at which our first
    effect appeared, key known, window open, attempts left, resource version, version the worker will send."""
    pc, ledger, flight, applied, born, known, open_, left, version, expected = s

    def to(**change):
        now = dict(zip(FIELDS, s)) | change
        return tuple(now[f] for f in FIELDS)

    keyed, versioned = strategy in ("key", "key_forever"), strategy == "versioned"
    # The network, the destination and the other writer act at any time, also after the worker stopped.
    for sent in sorted(set(flight)):
        rest = list(flight)
        rest.remove(sent)
        rest = tuple(rest)
        yield "request dropped", to(flight=rest)
        refused = (keyed and known) or (versioned and sent != version)
        after = {"flight": rest, "known": True}
        if not refused:
            after |= {"applied": min(CAP, applied + 1), "version": version + versioned}
            after["born"] = born or version + 1
        yield ("request refused" if refused else "request applied") + ", response lost", to(**after)
        if pc == "wait":
            # A refused versioned write proves nothing by itself: an earlier copy may be the one that won.
            reply = "start" if refused and versioned else "ack"
            yield (
                ("request refused" if refused else "request applied") + ", response received",
                to(**after, pc=reply),
            )
    if versioned and version < OTHERS + bool(applied):
        yield "another writer moves the version", to(version=version + 1)
    if strategy == "key" and known and not flight:
        yield "key retention ends", to(known=False)
    if strategy == "expiring" and open_:
        yield "deadline passes, late requests refused", to(flight=(), open_=False)
    if pc in ("done", "unknown"):
        return
    if pc != "start":
        yield "crash or timeout", to(pc="start")
    if pc == "start":
        if ledger in ("done", "unknown"):
            yield f"stop {ledger}", to(pc=ledger)
        elif ledger == "empty" and not versioned:
            yield "begin", to(pc="send", ledger="empty" if strategy == "replay" else "intent")
        elif strategy == "record_unknown":
            yield "record unknown", to(ledger="unknown")
        elif keyed:
            yield "retry same key", to(pc="send")
        elif strategy in ("lookup", "versioned") or not open_:
            if applied:
                yield "read: present", to(ledger="done")
            if stale or not applied:
                newest = version if not applied else born - 1  # snapshots without our effect
                for v in range(0 if stale else newest, newest + 1) if versioned else (0,):
                    yield "read: absent", to(pc="send", expected=v)
    elif pc == "send" and left:
        yield (
            "send",
            to(pc="wait", flight=tuple(sorted((*flight, expected))), open_=True, left=left - 1),
        )
    elif pc == "ack":
        yield "record done", to(pc="start", ledger="done")


FIELDS = (
    "pc",
    "ledger",
    "flight",
    "applied",
    "born",
    "known",
    "open_",
    "left",
    "version",
    "expected",
)


def explore(strategy, attempts=3, stale=False):
    if strategy not in STRATEGIES or not 1 <= attempts <= 5:
        raise ValueError("invalid_request")
    start = ("start", "empty", (), 0, 0, False, False, attempts, 0, 0)
    parent, queue = {start: None}, deque([start])
    successors = {}
    while queue:
        state = queue.popleft()
        successors[state] = list(moves(state, strategy, stale))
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
    return explore(payload["strategy"], payload.get("attempts", 3), payload.get("stale", False)) | {
        "assumptions": [
            "worker_ledger_is_durable",
            "destination_applies_each_delivered_request_atomically",
            "a_read_is_one_consistent_snapshot_and_fresh_unless_stale_is_set",
            "versioned_requires_an_atomic_compare_and_write_at_the_destination",
            "expiring_requires_a_destination_that_enforces_the_deadline_with_its_own_clock",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
