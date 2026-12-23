"""Synthetic fixture only. In production the observer runs separately."""

import hashlib
import json
import os
from contextlib import ExitStack

from ais_client import Client


def run():
    with ExitStack() as stack:

        def client(role):
            return stack.enter_context(
                Client(os.environ["AIS_API_URL"], os.environ["AIS_" + role + "_KEY"])
            )

        manager, agent, observer = map(client, ("MANAGER", "AGENT", "OBSERVER"))
        items = {f"invoice-{i:03d}": 1 for i in range(100)}
        job = manager.create_job(items, "100 factures")["id"]
        manager.create_contract(job, minimum_coverage="1", maximum_cost_micros=34_200_000)
        manager.budget(job, 34_000_000)
        claims = [{"item": item, "status": "success"} for item in items]
        agent.record({"job_id": job, "event_id": job + "-claim", "data": {"items": claims}})
        proofs = [
            c | {"sha256": hashlib.sha256(c["item"].encode()).hexdigest()} for c in claims[:90]
        ]
        charges = [
            {
                "charge_id": str(i),
                "amount_micros": amount,
                "category": category,
                "attempt": str(i % 3),
                "outcome": "failed" if i == 3 else "success",
                "model": "m1" if i < 3 else "m2",
                "basis": "billed",
            }
            for i, (category, amount) in enumerate(
                zip(
                    ["model", "tool", "infra", "model", "human"],
                    [12500000, 4200000, 2400000, 5100000, 10000000],
                    strict=True,
                )
            )
        ]
        batch = {
            "job_id": job,
            "event_id": job + "-observed",
            "data": {"items": proofs, "charges": charges},
        }
        observer.record(batch)
        closed = manager.close_job(job)
        return {
            "overclaimed": len(manager.discrepancies(job)["overclaimed_items"]),
            "claimed": closed["claimed"],
            "validated": manager.coverage(job)["validated"],
            "missing": manager.missing(job)["items"],
            "violations": manager.violations(job)["violations"],
            "valid": manager.validate(job)["valid"],
            "total_micros": manager.costs(job)["total_micros"],
            "duplicate": observer.record(batch)["duplicate"],
            "replay": manager.replay(job)["matches"],
        }


if __name__ == "__main__":
    print(json.dumps(run()))
