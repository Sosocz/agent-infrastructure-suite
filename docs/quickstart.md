# Quickstart

This walk-through is executed as a test (`tests/api/test_docs.py`), so every line below runs as printed.
`API_URL` is your API address, for example `https://api.example.com`.

## 1. Create an account and keys

Sign up in the portal (`/signup`) or with the SDK. Verify your email, then create **one API key per process
and role**: the process that does the work holds an `agent` key; the process that checks it holds an
`observer` key. An agent can never attest its own work.

```python
from ais_client import AccountClient, Client

account = AccountClient(API_URL)
signup = account.signup("dev@example.com", "a long passphrase", "Acme")
# The verification code arrives by email. A development server (AIS_DEV_MODE=1) returns it directly.
account.verify_email(signup["email_verification"]["token"])
org = signup["organization"]["id"]

products = ["coverage", "contracts", "economics"]
manager_key = account.create_api_key(org, name="ci-manager", role="manager", modules=products)[
    "key"
]
agent_key = account.create_api_key(org, name="invoice-agent", role="agent", modules=products)["key"]
observer_key = account.create_api_key(org, name="checker", role="observer", modules=products)["key"]
```

Each key is shown once; only its SHA-256 digest is stored. Keep keys in your secret manager.

## 2. Declare the mission and its contract before the agent starts

```python
manager = Client(API_URL, manager_key)
items = {"invoice-001": 1, "invoice-002": 1, "invoice-003": 1}
job = manager.create_job(items, "March invoices", critical=["invoice-003"])["id"]
manager.create_contract(job, minimum_coverage="1", maximum_cost_micros=5_000_000)
```

The contract cannot change afterwards. `critical` items must each be proved, whatever the threshold.

## 3. The agent reports, an independent observer proves

```python
agent = Client(API_URL, agent_key)
agent.record(
    {
        "event_id": "run-1",
        "job_id": job,
        "data": {"items": [{"item": name, "status": "success"} for name in items]},
    }
)

observer = Client(API_URL, observer_key)
observer.record(
    {
        "event_id": "check-1",
        "job_id": job,
        "data": {
            "items": [
                {"item": "invoice-001", "status": "success", "sha256": "a" * 64},
                {"item": "invoice-003", "status": "success", "sha256": "b" * 64},
            ],
            "charges": [
                {
                    "charge_id": "llm-1",
                    "amount_micros": 1_200_000,
                    "category": "model",
                    "basis": "billed",
                    "attempt": "1",
                    "model": "model-a",
                    "outcome": "success",
                }
            ],
        },
    }
)
```

Events are idempotent: resend exactly the same event with the same `event_id` after a timeout.

## 4. Close and read the decision

```python
manager.close_job(job)
report = manager.report(job)
assert report["decision"] == "reject"  # invoice-002 was claimed but never proved
assert manager.missing(job)["items"] == ["invoice-002"]
assert manager.discrepancies(job)["overclaimed_items"] == ["invoice-002"]
assert manager.costs(job)["total_micros"] == 1_200_000
```

The decision is `accept`, `reject` or `unknown` (open mission, or evidence still pending). Coverage counts
only observer proofs; the agent's claims are reported separately as `overclaimed_items`.

## 5. Next steps

- Large missions: [statistical certification](certification.md) checks a committed random sample instead of
  every item, with a risk limit you fix in the contract.
- Signed certificates: `manager.certificate(job)` and `manager.export_certificate(job)`
  ([Certification](certification.md)).
- Agents that speak MCP: see [SDKs and MCP](sdks.md).
