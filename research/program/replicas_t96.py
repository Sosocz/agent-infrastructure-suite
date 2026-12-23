"""Tail latency and integrity of digest-checked replicas with injected faults.

Protocol, fixed before the first run. Three simulated replicas serve 64 KiB after 5 to 10 ms.
Each call independently stalls for 250 ms (5%), fails (5%) or returns altered bytes (5%).
- H1: every accepted answer has the right digest. The unchecked baseline accepts altered bytes.
- H2: hedging at 20 ms cuts the 99th percentile by half compared with sequential failover.
- H3: it costs at most 15% more requests than sequential failover.
The first run was void: the altered byte equalled the original one, so nothing was corrupted.
Delays are sleeps on one machine: no network, no geography.

Run: PYTHONPATH=sdk/python python -m research.program.replicas_t96 [output.json]
"""

import json
import random
import sys
from hashlib import sha256
from pathlib import Path
from statistics import quantiles
from threading import Lock
from time import perf_counter, sleep

from ais_client.replicas import NoValidReplica, fetch

CALLS, DATA = 800, bytes(range(256)) * 256
DIGEST = sha256(DATA).hexdigest()


class Replicas:
    def __init__(self, seed):
        self.rng, self.lock, self.requests = random.Random(seed), Lock(), 0

    def call(self):
        with self.lock:
            self.requests += 1
            draw, delay = self.rng.random(), self.rng.uniform(0.005, 0.01)
        sleep(0.25 if draw < 0.05 else delay)
        if draw >= 0.95:
            raise ConnectionError
        return b"\1" + DATA[1:] if draw >= 0.9 else DATA


def run(policy, seed):
    pool = Replicas(seed)
    sources = {f"r{i}": pool.call for i in range(3)}
    times, wrong, failed = [], 0, 0
    for _ in range(CALLS):
        start = perf_counter()
        try:
            if policy == "first_answer_unchecked":
                for _ in range(3):
                    try:
                        data = pool.call()
                        break
                    except ConnectionError:
                        continue
                else:
                    raise NoValidReplica({})
            else:
                hedge = 0.02 if policy == "ais_hedged" else 60
                data, _ = fetch(DIGEST, sources, hedge_seconds=hedge)
            wrong += sha256(data).hexdigest() != DIGEST
        except NoValidReplica:
            failed += 1
        times.append(perf_counter() - start)
    cut = quantiles(times, n=100)
    return {
        "p50_ms": round(1000 * cut[49], 1),
        "p95_ms": round(1000 * cut[94], 1),
        "p99_ms": round(1000 * cut[98], 1),
        "wrong_content_accepted": wrong,
        "unavailable": failed,
        "requests_per_call": round(pool.requests / CALLS, 3),
    }


def main():
    table = {p: run(p, 96) for p in ("first_answer_unchecked", "checked_sequential", "ais_hedged")}
    ours, sequential = table["ais_hedged"], table["checked_sequential"]
    return {
        "lot": "T96",
        "kind": "injected_faults_not_network_evidence",
        "calls": CALLS,
        "verdicts": {
            "H1_integrity": ours["wrong_content_accepted"] == 0
            and table["first_answer_unchecked"]["wrong_content_accepted"] > 0,
            "H2_tail_halved": ours["p99_ms"] <= sequential["p99_ms"] / 2,
            "H3_request_overhead": ours["requests_per_call"]
            <= 1.15 * sequential["requests_per_call"],
        },
        "policies": table,
    }


if __name__ == "__main__":
    text = json.dumps(main(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
