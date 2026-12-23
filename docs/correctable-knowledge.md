# Correctable knowledge, shared statements, graded autonomy

Capabilities added in T92 to T98. The Python blocks below are executed by the test suite
(`tests/api/test_docs.py`). Measurements and limits are in [T97-STATUS.md](T97-STATUS.md) and
[T98-STATUS.md](T98-STATUS.md).

| Capability | REST | Python | MCP |
|---|---|---|---|
| Web of correctable conclusions | `/v1/audit/web` | `client.web` | `ais_audit_web_*` |
| Graded autonomy | `/v1/audit/autonomy` | `client.autonomy` | `ais_audit_autonomy_*`, without create, approve and reset |
| Federation of signed statements | `/v1/knowledge/federation` | `client.federation`, `ais_client.federation` | `ais_federation_*`, without trust decisions |
| Private statistics | `/v1/datasets/{id}/privacy` | `client.datasets` | `ais_privacy_budget`, `ais_release_statistics` |
| Secure sum | `/v1/datasets/{id}/secure-sums` | `ais_client.secure_sum` | `ais_open_secure_sum`, `ais_secure_sum_status`, `ais_close_secure_sum_step` |
| Fair attention queue | `/v1/sync/attention/policy` | `client.set_attention_policy` | `ais_sync_set_attention_policy` |
| Context packing, replicas | none, runs in the client | `ais_client.context`, `ais_client.replicas` | `ais_pack_context` |

Decisions reserved for people are absent from MCP: changing an autonomy policy, approving a permit,
trusting an issuer, opening a privacy budget. The TypeScript SDK has the same REST methods as Python.

The examples need the address `API_URL`, manager, approver and observer keys of one organization, and the
identifiers `OBSERVER_ID` and `AGENT_ID` of the observer and agent keys. The approver key belongs to another person than the
manager key: whoever asks for a permit cannot approve it.

```python
from hashlib import sha256

from ais_client import Client

manager = Client(API_URL, MANAGER_KEY)
approver = Client(API_URL, APPROVER_KEY)
observer = Client(API_URL, OBSERVER_KEY)
digest = lambda text: sha256(text.encode()).hexdigest()
```

## 1. A conclusion follows its sources

A conclusion lists the facts it depends on. When a source corrects itself, the refresh finds the
conclusions concerned and issues signed notices.

```python
feed = manager.signal.register_feed({"request_id": "stock", "publisher": OBSERVER_ID})["id"]
fact = {"fact": "bike", "observed_at": "2026-01-01T00:00:00Z", "ttl_seconds": 10**9}
observer.signal.publish(feed, fact | {"event_id": "1", "version": "v1", "present": True})

web = manager.web.create("orders", [feed])["id"]
manager.web.publish(web, {
    "request_id": "r1",
    "claim": "can-ship",
    "statement_sha256": digest("The bike can ship today."),
    "supports": [[{"kind": "fact", "feed": feed, "fact": "bike", "match": "any"}]],
})
before = manager.web.read(web, "can-ship")

observer.signal.publish(feed, fact | {
    "event_id": "2", "previous_version": "v1", "version": "v2",
    "present": False, "coverage_complete": True,
})
stale = manager.web.read(web, "can-ship")  # current is false: a correction is waiting
manager.web.refresh(web)
after = manager.web.read(web, "can-ship")
```

`status` goes from `supported` to `contradicted`. Always read `current` too. The service checks the
declared rules and does not judge whether the source tells the truth.

## 2. Autonomy earned from observed results

An agent starts supervised. It gains a level when independently observed failures support a rate below
the limit, and loses it when an alarm fires, evidence expires or its model changes.

```python
ladder = manager.autonomy.create({
    "request_id": "refunds",
    "agent": AGENT_ID,
    "observer": OBSERVER_ID,
    "capability": "refund",
    "model_revision": "model-1",
    "levels": [{"name": "small", "max_failure_ppm": 50_000, "max_loss": 20, "audit_ppm": 200_000}],
    "risk_ppm": 50_000,
    "alarm_run": 1000,
    "evidence_ttl_seconds": 30 * 86400,
})["id"]
action = digest("refund order 7, 12 EUR")
permit = manager.autonomy.request_permit(
    ladder, {"request_id": "p1", "action_sha256": action, "loss": 12, "reversible": True}
)
approver.autonomy.approve(ladder, permit["id"])
manager.autonomy.redeem(ladder, permit["id"], action)
observer.autonomy.observe(
    ladder, {"permit": permit["id"], "outcome": "success", "evidence_sha256": digest("bank receipt")}
)
```

A permit is an AIS decision. The system that performs the action must require it.

## 3. Statements signed by another organization

The issuer signs with its own key and AIS never holds it. Each organization decides which issuers it
trusts and for which subjects.

```python
from ais_client.federation import Issuer
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

issuer = Issuer(Ed25519PrivateKey.generate())
manager.federation.trust(
    {"public_key": issuer.root_key, "namespaces": ["parts/"], "max_silence_seconds": 60}
)
sheet = b"torque: 40 Nm"
manager.federation.append([
    issuer.claim(
        "parts/bolt-7", sha256(sheet).hexdigest(), schema="text", license="CC-BY-4.0", ttl_seconds=3600
    )
])
answer = manager.federation.resolve("parts/bolt-7")
```

`ais_client.federation.pull(local, remote)` copies logs between two installations. An issuer that signs
two versions of the same position is marked as equivocating on every node that receives the proof. A
silent issuer stops being usable after `max_silence_seconds`.

The content can come from any replica, because its digest is signed:

```python
from ais_client.replicas import fetch

content, report = fetch(
    answer["content_sha256"], {"near": lambda: b"altered copy", "origin": lambda: sheet}
)
```

## 4. Statistics about people, with a budget

```python
data = manager.datasets.register(b"rows", source="survey", license="CC-BY-4.0", personal_data=True)["id"]  # SPDX
manager.datasets.set_privacy_budget(data, 100_000, "person")  # rho = 0.1
release = manager.datasets.release_statistics(data, {
    "request_id": "first",
    "rho_micro": 20_000,
    "sensitivity_squared": 1,  # one person changes this count by at most 1
    "statistics": {"respondents": 412},
})
```

The noise is drawn exactly and charged to the budget. A repeated request returns the first answer at no
cost, and the budget can only be lowered. The declared sensitivity must be right: AIS receives totals and
cannot check how much one person contributes. AIS itself sees the exact totals.

### When nobody may see the exact numbers

In a secure sum, each party masks its own numbers and adds a share of the noise before sending them.
AIS relays messages and publishes the noisy total. Every party already knows the public keys of the others.

```python
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import mkdtemp

from ais_client.secure_sum import Journal, Participant, SecureSum
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

public = lambda key: key.public_key().public_bytes_raw().hex()
clinics = {Ed25519PrivateKey.generate(): count for count in (120, 80, 200)}
known = {public(key) for key in clinics}
sums = SecureSum(manager, data)
terms = sums.open({
    "request_id": "patients",
    "participants": sorted(known),
    "threshold": 3,
    "colluders": 1,
    "statistics": ["patients"],
    "low": 0,
    "high": 10_000,
    "unit": "person",
    "sensitivity_squared": 1,
    "rho_micro": 50_000,
})

def take_part(clinic):  # on the machine of each clinic, with an `agent` key of its own
    key, count = clinic
    journal = Journal(Path(mkdtemp()) / "journal.json", 1_000_000)
    party = Participant(key, terms["terms"], {"patients": count},
                        trusted=known, journal=journal, sensitivity_squared=1)
    return sums.take_part(terms["id"], party, poll=0.05)

with ThreadPoolExecutor(3) as pool:
    total = list(pool.map(take_part, clinics.items()))[0]["result"]
```

If a party disappears, the manager calls `close_step` and the others finish, as long as the threshold is
met. AIS keeps no message after the round. The method is published, but **this implementation has had no
external cryptographic review**, and a dishonest party can still submit false numbers.

## 5. Less context for the same question

```python
from ais_client.context import pack

passages = {
    "bolt": "The bolt takes a torque of 40 Nm.",
    "office": "The office closes at noon.",
    "paint": "Paint dries in two hours.",
}
packed = pack("What torque for the bolt?", passages, 40)
```

By default the ranking is BM25, without a model. On our test, embeddings found the useful passage more
often: pass their scores with `relevance` when you have them.
