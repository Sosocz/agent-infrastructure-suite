"""Bounded linearizability search over observed invocation/response histories."""

import json
from copy import deepcopy
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    start: int
    end: int
    actor: str
    request: dict | None
    status: int
    response: dict


def linearization(initial, events, transition, final, *, limit=100_000):
    """Find a sequential witness preserving real-time precedence, or exhaust the search.

    transition(state, event) must return the expected (status, response).
    Failed transactions discard the candidate state. final(state) checks the
    subsequent observed snapshot.
    A capped search raises, rather than reporting an inconclusive history as valid.
    """
    predecessors = [
        sum(1 << j for j, other in enumerate(events) if other.end < event.start) for event in events
    ]
    complete = (1 << len(events)) - 1
    failed = set()
    visits = 0
    order = sorted(range(len(events)), key=lambda i: events[i].end)

    def matching(state, done):
        for i in order:
            if done & (1 << i) or predecessors[i] & ~done:
                continue
            event = events[i]
            candidate = deepcopy(state)
            if transition(candidate, event) == (event.status, event.response):
                yield i, state if event.status >= 400 else candidate

    def search(state, done):
        nonlocal visits
        visits += 1
        if visits > limit:
            raise RuntimeError("linearization search limit exceeded")
        # A currently valid no-op can always be moved to the front of a valid
        # remaining witness: every real-time predecessor has already executed,
        # and the operation leaves the state unchanged. This eliminates the
        # exponential permutations of failed requests, replays and reads.
        prefix = []
        while done != complete:
            unchanged = next(
                (i for i, candidate in matching(state, done) if candidate == state), None
            )
            if unchanged is None:
                break
            prefix.append(unchanged)
            done |= 1 << unchanged
        if done == complete:
            return prefix if final(state) else None
        key = (done, json.dumps(state, sort_keys=True, separators=(",", ":")))
        if key in failed:
            return None
        # Completion order is just a search heuristic, never an ordering constraint.
        for i, candidate in matching(state, done):
            suffix = search(candidate, done | (1 << i))
            if suffix is not None:
                return [*prefix, i, *suffix]
        failed.add(key)
        return None

    return search(deepcopy(initial), 0), visits
