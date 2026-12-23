"""Compare read counts for a consented audit and exhaustive inspection of the same batch."""
import json
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import httpx
from demos.loopback import local_server


def run():
    artifacts = {f"item-{i}": f"valid artifact {i}".encode() for i in range(1000)}
    manifest = {k: sha256(v).hexdigest() for k, v in artifacts.items()}
    critical = "item-0"
    with local_server() as base, ExitStack() as stack:
        from backend.core import issue, revoke

        org = uuid4().hex

        def client(role):
            kid, key = issue(org, role, ["audit"])
            stack.callback(revoke, kid)
            return kid, stack.enter_context(httpx.Client(base_url=base + "/v1/audit/",
                                                         headers={"X-API-Key": key}))

        _, manager = client("manager")
        observer_id, observer = client("observer")
        job = manager.post("prepare", json={
            "observer": observer_id, "request_id": "trial", "critical": [critical],
            "consent": True, "minimum_coverage": "0.9", "risk_limit": "0.05",
            "campaign": {"family": "trial", "budget": "0.05", "criterion_sha256": "a" * 64,
                         "revision": "r1", "artifacts": manifest},
        }).raise_for_status().json()
        job_id = job["id"]
        audit = manager.post(f"{job_id}/start").raise_for_status().json()
        checked = set()
        while audit["guarantee"] is None:
            batch = set(audit["next_items"]) | {critical}
            batch -= checked
            assert batch
            observer.post("observe", json={
                "scope": job["scope"], "job_id": job_id, "event_id": f"batch-{len(checked)}",
                "data": {"items": [{"item": k, "status": "success", "sha256": sha256(artifacts[k]).hexdigest()}
                                   for k in sorted(batch)]},
            }).raise_for_status()
            checked.update(batch)
            audit = manager.get(f"{job_id}/status").raise_for_status().json()["audit"]
        decision = manager.post(f"{job_id}/finalize").raise_for_status().json()["decision"]
        exhaustive = sum(sha256(v).hexdigest() == manifest[k] for k, v in artifacts.items())
        assert exhaustive == len(artifacts) and decision == "accept" and critical in checked
        return {"population": len(artifacts), "exhaustive_reads": exhaustive, "audit_reads": len(checked),
                "critical_reads": 1, "audit_decision": decision, "risk_limit": audit["risk_limit"],
                "scope": "One defect-free synthetic batch; counts exclude creation of the shared manifest."}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
