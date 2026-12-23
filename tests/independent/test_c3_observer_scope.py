"""Authentic but misbound provider evidence must never reach the observer API."""

import json
import sqlite3

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


@pytest.mark.parametrize(
    "change",
    [
        "org",
        "provider",
        "unit",
        "final",
        "amount",
        "job",
        "usage_id",
        "state",
        "action",
        "target",
        "trusted_org",
        "overcharge",
    ],
)
def test_observer_rejects_signed_evidence_outside_current_scope(tmp_path, change):
    from demos.recover_booking import POOL, observe

    signer = Ed25519PrivateKey.generate()
    pin = signer.public_key().public_bytes_raw().hex()
    attempt = {
        "operation": "op",
        "binding": "bound",
        "organization": "org",
        "state": "unknown",
        "intent": {
            "provider_key": pin,
            "provider": "calendar",
            "parameters": {"job": "job"},
            "action": "book",
            "target": "room",
        },
    }
    receipt = {
        "operation": "op",
        "scope": "bound",
        "pool": POOL,
        "outcome": "charged",
        "org": "org",
        "provider": "calendar",
        "unit": "DEMO-credit-v1",
        "final": True,
        "amount": 7,
        "usage_id": "booking-quote",
    }
    organization = "org"
    if change == "job":
        attempt["intent"]["parameters"]["job"] = "other"
    elif change == "state":
        attempt["state"] = "confirmed"
    elif change in {"action", "target"}:
        attempt["intent"][change] = "other"
    elif change == "trusted_org":
        organization = "other"
    elif change == "overcharge":
        receipt["amount"] = 11
    else:
        receipt[change] = {"final": False, "amount": True}.get(change, "other")

    def canonical(obj):
        return json.dumps(
            obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()

    effect = {
        "outcome": "confirmed",
        "signature": signer.sign(canonical(["ais.provider.v1", attempt, "confirmed"])).hex(),
    }
    path = tmp_path / "ledger.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE receipts(operation, applied, proof)")
        db.execute("CREATE TABLE usage(operation, proof, signature)")
        db.execute("INSERT INTO receipts VALUES (?,?,?)", ("op", 1, json.dumps(effect)))
        db.execute(
            "INSERT INTO usage VALUES (?,?,?)",
            (
                "op",
                json.dumps(receipt),
                signer.sign(canonical(["ais.economics.receipt.v1", receipt])).hex(),
            ),
        )
    with pytest.raises(ValueError, match="Observation scope mismatch"):
        observe(
            {
                "ledger": str(path),
                "attempt": attempt,
                "pin": pin,
                "job": "job",
                "endpoint": "http://127.0.0.1:1",
                "key": "unusable",
                "organization": organization,
                "quote_id": "booking-quote",
            }
        )


@pytest.mark.parametrize("change", [None, "manifest", "plan", "checkpoint", "job", "reusable"])
def test_recovery_checkpoint_is_bound(change):
    from hashlib import sha256

    from demos.recover_booking import recovery_checkpoint

    attempt = {
        "organization": "org",
        "operation": "op",
        "state": "unknown",
        "intent": {"parameters": {"job": "job"}},
    }
    checkpoint = json.dumps(attempt)
    manifest = {
        "goal": "Reconcile the uncertain booking",
        "dependencies": {"attempt": [], "reconcile": ["attempt"]},
        "completed": ["attempt"],
        "artifacts": {"attempt": sha256(checkpoint.encode()).hexdigest()},
    }
    canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = sha256(canonical.encode()).hexdigest()
    transfer = {
        "manifest": manifest,
        "canonical_json": canonical,
        "manifest_sha256": digest,
        "plan": {"ready": ["reconcile"], "required_results": ["attempt"]},
        "reusable": [],
    }
    config = {
        "manifest_sha256": digest,
        "checkpoint": checkpoint,
        "organization": "org",
        "operation": "op",
        "job": "job",
    }
    if change == "manifest":
        manifest["goal"] = "Repeat booking"
    elif change == "plan":
        transfer["plan"]["ready"] = ["attempt"]
    elif change == "checkpoint":
        config["checkpoint"] += " "
    elif change == "job":
        config["job"] = "other"
    elif change == "reusable":
        transfer["reusable"] = ["attempt"]
    if change:
        with pytest.raises(ValueError):
            recovery_checkpoint(transfer, config)
    else:
        assert recovery_checkpoint(transfer, config) == attempt


def test_child_process_does_not_inherit_credentials(monkeypatch):
    import subprocess
    import sys

    from demos.recover_booking import child_env

    names = [
        "DATABASE_URL",
        "TEST_DATABASE_URL",
        "TEST_ADMIN_DATABASE_URL",
        "AIS_SIGNING_KEY_FILE",
        "STRIPE_API_KEY",
        "HTTP_PROXY",
    ]
    for name in names + ["AIS_API_KEY"]:
        monkeypatch.setenv(name, "synthetic-parent-secret")
    code = (
        "import os; assert all(name not in os.environ for name in "
        + repr(names)
        + "); assert os.environ['AIS_API_KEY'] == 'synthetic-agent'"
    )
    subprocess.run(
        [sys.executable, "-I", "-c", code],
        check=True,
        timeout=10,
        env=child_env() | {"AIS_API_KEY": "synthetic-agent"},
    )
