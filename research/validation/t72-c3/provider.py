"""Single-use HTTP provider. Separate effect ledger and independent recovery fence."""

import json
import os
import sqlite3
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def canonical(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def main():
    # -I provider process loads only the operator-selected local adapter.
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from integrations.verify.recovery import RecoveryAuthority, RecoveryRefused

    config = json.loads(sys.stdin.readline())
    signer = Ed25519PrivateKey.generate()
    key = signer.public_key().public_bytes_raw().hex()
    db = sqlite3.connect(config["ledger"])
    db.execute("CREATE TABLE receipts (operation TEXT PRIMARY KEY, applied INTEGER, proof TEXT)")
    db.execute("CREATE TABLE usage (operation TEXT PRIMARY KEY, proof TEXT, signature TEXT)")
    db.commit()
    quote = None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if (
                self.path != "/apply"
                or self.headers.get("Authorization") != "Bearer " + config["token"]
            ):
                self.send_error(403)
                return
            attempt = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if quote is not None and (
                self.headers.get("X-AIS-Economic-Pool") != quote["pool"]
                or self.headers.get("X-AIS-Economic-Quote-Id") != quote["quote_id"]
                or (quote["org"], quote["actor"], quote["operation"], quote["scope"])
                != (
                    attempt["organization"],
                    attempt["actor"],
                    attempt["operation"],
                    attempt["binding"],
                )
                or quote["provider"] != attempt["intent"]["provider"]
            ):
                self.send_error(409)
                return
            if config["fault"] == "before":
                os._exit(41)
            authority = RecoveryAuthority(config["authority"], config["authority_org"], 1)
            try:
                authority.consume(self.headers.get("X-AIS-Recovery-Ticket"), attempt)
            except RecoveryRefused:
                self.send_error(409)
                return
            intent = attempt["intent"]
            allowed = (
                attempt["actor"] == config["actor"]
                and attempt["organization"] == config["org"]
                and attempt["provider_idempotency_key"] == attempt["operation"]
                and intent["provider_key"] == key
                and all(intent[k] == v for k, v in config["expected"].items())
                and config["permitted"]
                and time.time_ns() // 1000000 + config["skew_ms"] < attempt["expires_ms"]
            )
            if quote is not None:
                # The destination owns the quote and its actual charge. A caller header alone
                # cannot change either, or extend the provider's deadline.
                allowed = allowed and (
                    time.time_ns() // 1000000 + config["skew_ms"] < quote["expires_ms"]
                    and 7 <= quote["bound"]
                )
            state = "confirmed" if allowed else "rejected"
            data = json.dumps(
                ["ais.provider.v1", attempt, state],
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode()
            proof = json.dumps({"outcome": state, "signature": signer.sign(data).hex()})
            with db:
                db.execute(
                    "INSERT INTO receipts VALUES (?,?,?)",
                    (attempt["operation"], int(allowed), proof),
                )
                if quote is not None:
                    usage = {
                        k: quote[k]
                        for k in ("org", "pool", "operation", "provider", "scope", "unit")
                    }
                    usage.update(
                        amount=7 if allowed else 0,
                        usage_id=quote["quote_id"],
                        outcome="charged" if allowed else "no_effect_final",
                        final=True,
                    )
                    signature = signer.sign(canonical(["ais.economics.receipt.v1", usage])).hex()
                    db.execute(
                        "INSERT INTO usage VALUES (?,?,?)",
                        (attempt["operation"], canonical(usage).decode(), signature),
                    )
            if config["fault"] == "after":
                os._exit(42)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(proof.encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.timeout = 15
        print(json.dumps([server.server_port, key]), flush=True)
        if config.get("funded"):
            request = json.loads(sys.stdin.readline())
            quote = {
                "org": config["org"],
                "actor": config["actor"],
                "provider": config["expected"]["provider"],
                "operation": request["operation"],
                "scope": request["scope"],
                "expires_ms": request["expires_ms"],
                "pool": "booking-budget",
                "quote_id": "booking-quote",
                "unit": "DEMO-credit-v1",
                "bound": 10,
            }
            signature = signer.sign(canonical(["ais.economics.bound.v1", quote])).hex()
            print(json.dumps([quote, signature]), flush=True)
        server.handle_request()
    db.close()


if __name__ == "__main__":
    main()
