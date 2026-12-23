"""R13: adversarial cases run against BOTH offline verifiers (Python backend.attestations, TypeScript SDK).

Keys are ephemeral, generated in memory, never written. Payloads are hand-built with an independent DSSE
PAE implementation (DSSE spec, protocol.md) so that the verifiers are not checked against their own signer.
    .venv/Scripts/python research/validation/r13_adversarial.py
"""

import json
import pathlib
import subprocess
import sys
from base64 import b64encode
from hashlib import sha256

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import attestations

MEDIA = attestations.MEDIA


def pae(payload_type: str, body: bytes) -> bytes:
    t = payload_type.encode()
    return b"DSSEv1 %d %s %d %s" % (len(t), t, len(body), body)


def raw(key: Ed25519PrivateKey) -> bytes:
    return key.public_key().public_bytes_raw()


def kid(key) -> str:
    return sha256(raw(key)).hexdigest()


def envelope(body: bytes, key, *, payload_type=MEDIA, keyid=None, sig=None):
    signature = sig if sig is not None else key.sign(pae(payload_type, body))
    return {
        "payloadType": payload_type,
        "payload": b64encode(body).decode(),
        "signatures": [{"keyid": keyid or kid(key), "sig": b64encode(signature).decode()}],
    }


def claims(key, **over):
    base = {
        "schema_version": "ais.mission-certificate/1",
        "key_id": kid(key),
        "organization": "org-a",
        "job_id": "job-1",
        "scope": {"revision": "r1", "data_version": "d1", "rule_version": "v1"},
        "policy": "3",
        "rules_version": "missions/3+1.1.0",
        "issued_at": "2026-12-15T01:00:00+00:00",
        "closed_at": "2026-12-15T00:59:00+00:00",
        "contract_digest": "a" * 64,
        "manifest_digest": "b" * 64,
        "snapshot_digest": "c" * 64,
        "evidence_digest": "d" * 64,
        "event_count": "3",
        "journal_offset": "7",
        "decision": "accept",
        "checks": {
            "closed": True,
            "contract": True,
            "coverage": True,
            "replay": True,
            "not_revoked": True,
        },
        "rules": {"minimum_coverage": "0.9"},
        "coverage_lower": {"num": "9", "den": "10"},
        "coverage_upper": {"num": "1", "den": "1"},
        "cost_lower_micros": "100",
        "cost_upper_micros": "100",
        "ledger_complete": True,
    }
    base.update(over)
    return base


MEDIA_V2 = attestations.MEDIA_V2
GUARANTEE = {
    "kind": "statistical",
    "method": "ppr_confidence_sequence",
    "risk_limit": "0.05",
    "prior_a": "1",
    "prior_b": "1",
    "population": "200",
    "tolerance": "10",
    "checked": "98",
    "defects": "0",
    "state": "certified",
    "seed_digest": "e" * 64,
}


def claims_v2(key, guarantee=None, **over):
    checks = {
        "closed": True,
        "contract": True,
        "sample_audit": True,
        "replay": True,
        "not_revoked": True,
    }
    return {
        # population 200, tolerance 200 - ceil(0.95 * 200) = 10; 98 clean checks certify at 0.05
        # (independent recomputation in coord/claude.md 15/12, not taken from the engine).
        **claims(
            key,
            **{
                "schema_version": "ais.mission-certificate/2",
                "checks": checks,
                "rules": {"minimum_coverage": "0.95"},
                **over,
            },
        ),
        "guarantee": {**GUARANTEE, **(guarantee or {})},
    }


def body_of(c) -> bytes:
    return json.dumps(c, separators=(",", ":")).encode()


def registry(*entries):
    return {
        "keys": [{"organization": o, "public_key": raw(k).hex(), "state": s} for o, k, s in entries]
    }


def python_verdict(doc, trust, expected):
    try:
        r = attestations.verify(doc, attestations.Registry.model_validate(trust), **expected)
        return f"ok:{r['key_state']}:{r['current_validity']}"
    except (ValueError, TypeError, RecursionError):
        return "refused"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    k1, k2, k3 = (Ed25519PrivateKey.generate() for _ in range(3))
    exp = {
        "organization": "org-a",
        "job_id": "job-1",
        "scope": {"revision": "r1", "data_version": "d1", "rule_version": "v1"},
    }
    good = body_of(claims(k1))
    trust = registry(("org-a", k1, "active"))
    dup_decision = good.replace(b'"decision":"accept"', b'"decision":"reject","decision":"accept"')
    cases = {
        # name: (doc, trust, expected, expected verdict for a correct verifier)
        "valid": (envelope(good, k1), trust, exp, "ok:active:unknown"),
        "payload_byte_flipped": (
            {**envelope(good, k1), "payload": b64encode(good.replace(b"job-1", b"job-2")).decode()},
            trust,
            exp,
            "refused",
        ),
        "payload_type_swapped": (
            envelope(good, k1, payload_type="application/json"),
            trust,
            exp,
            "refused",
        ),
        "signer_not_in_registry": (envelope(body_of(claims(k2)), k2), trust, exp, "refused"),
        "key_of_other_org": (envelope(good, k1), registry(("org-b", k1, "active")), exp, "refused"),
        "ambiguous_registry": (
            envelope(good, k1),
            registry(("org-a", k1, "active"), ("org-a", k1, "revoked")),
            exp,
            "refused",
        ),
        "retired_key": (
            envelope(good, k1),
            registry(("org-a", k1, "retired")),
            exp,
            "ok:retired:unknown",
        ),
        "revoked_key": (
            envelope(good, k1),
            registry(("org-a", k1, "revoked")),
            exp,
            "ok:revoked:revoked",
        ),
        "rotation_old_and_new": (
            envelope(body_of(claims(k3)), k3),
            registry(("org-a", k1, "retired"), ("org-a", k3, "active")),
            exp,
            "ok:active:unknown",
        ),
        "wrong_job": (envelope(good, k1), trust, {**exp, "job_id": "job-9"}, "refused"),
        "wrong_scope": (envelope(good, k1), trust, {**exp, "scope": None}, "refused"),
        "decision_contradicts_checks": (
            envelope(
                body_of(
                    claims(
                        k1,
                        checks={
                            "closed": True,
                            "contract": False,
                            "replay": True,
                            "not_revoked": True,
                        },
                    )
                ),
                k1,
            ),
            trust,
            exp,
            "refused",
        ),
        "open_mission_signed": (
            envelope(
                body_of(
                    claims(
                        k1,
                        decision="pending",
                        checks={"closed": None, "replay": None, "not_revoked": True},
                    )
                ),
                k1,
            ),
            trust,
            exp,
            "refused",
        ),
        "replay_failed_signed": (
            envelope(
                body_of(
                    claims(
                        k1,
                        decision="reject",
                        checks={"closed": True, "replay": False, "not_revoked": True},
                    )
                ),
                k1,
            ),
            trust,
            exp,
            "refused",
        ),
        "claims_keyid_mismatch": (
            envelope(body_of(claims(k1, key_id=kid(k2))), k1),
            trust,
            exp,
            "refused",
        ),
        "two_signatures": (
            {**envelope(good, k1), "signatures": envelope(good, k1)["signatures"] * 2},
            trust,
            exp,
            "refused",
        ),
        "noncanonical_base64": (
            {**envelope(good, k1), "payload": b64encode(good).decode().rstrip("=") + "\n"},
            trust,
            exp,
            "refused",
        ),
        "signature_zeroed": (envelope(good, k1, sig=bytes(64)), trust, exp, "refused"),
        "not_utf8": (envelope(good.replace(b"job-1", b"job-\xff"), k1), trust, exp, "refused"),
        "number_instead_of_string": (
            envelope(good.replace(b'"event_count":"3"', b'"event_count":3'), k1),
            trust,
            exp,
            "refused",
        ),
        "duplicate_json_key": (envelope(dup_decision, k1), trust, exp, "refused"),
        "unknown_extra_claim": (
            envelope(body_of({**claims(k1), "certified_by": "regulator"}), k1),
            trust,
            exp,
            "refused",
        ),
        "missing_claim": (
            envelope(body_of({k: v for k, v in claims(k1).items() if k != "coverage_upper"}), k1),
            trust,
            exp,
            "refused",
        ),
        "coverage_ratio_zero_den": (
            envelope(body_of(claims(k1, coverage_lower={"num": "1", "den": "0"})), k1),
            trust,
            exp,
            "refused",
        ),
        "policy_2_claimed": (envelope(body_of(claims(k1, policy="2")), k1), trust, exp, "refused"),
        "pretty_printed_payload": (
            envelope(json.dumps(claims(k1), indent=1).encode(), k1),
            trust,
            exp,
            "refused",
        ),
        "reordered_keys": (
            envelope(body_of(dict(reversed(list(claims(k1).items())))), k1),
            trust,
            exp,
            "refused",
        ),
        "malformed_entry_other_org": (
            envelope(good, k1),
            {
                "keys": [
                    *trust["keys"],
                    {"organization": "org-z", "public_key": "XYZ", "state": "active"},
                ]
            },
            exp,
            "refused",
        ),
        "extra_field_in_registry": (
            envelope(good, k1),
            {"keys": [{**trust["keys"][0], "note": "x"}]},
            exp,
            "refused",
        ),
        # R15: statistical certificates (v2) must never pass for exhaustive ones (v1), and back.
        "v2_statistical_valid": (
            envelope(body_of(claims_v2(k1)), k1, payload_type=MEDIA_V2),
            trust,
            exp,
            "ok:active:unknown",
        ),
        "v2_relabelled_as_v1": (envelope(body_of(claims_v2(k1)), k1), trust, exp, "refused"),
        "v1_body_under_v2_type": (envelope(good, k1, payload_type=MEDIA_V2), trust, exp, "refused"),
        "v2_without_guarantee": (
            envelope(
                body_of(claims(k1, schema_version="ais.mission-certificate/2")),
                k1,
                payload_type=MEDIA_V2,
            ),
            trust,
            exp,
            "refused",
        ),
        "v2_also_claims_coverage": (
            envelope(
                body_of(
                    claims_v2(
                        k1,
                        checks={
                            "closed": True,
                            "coverage": True,
                            "sample_audit": True,
                            "replay": True,
                            "not_revoked": True,
                        },
                    )
                ),
                k1,
                payload_type=MEDIA_V2,
            ),
            trust,
            exp,
            "refused",
        ),
        "v2_continue_but_accepted": (
            envelope(body_of(claims_v2(k1, {"state": "continue"})), k1, payload_type=MEDIA_V2),
            trust,
            exp,
            "refused",
        ),
        "v2_defects_exceed_checked": (
            envelope(body_of(claims_v2(k1, {"defects": "99"})), k1, payload_type=MEDIA_V2),
            trust,
            exp,
            "refused",
        ),
        "v2_bad_risk_limit": (
            envelope(body_of(claims_v2(k1, {"risk_limit": "1/20"})), k1, payload_type=MEDIA_V2),
            trust,
            exp,
            "refused",
        ),
        "v1_claims_sample_audit": (
            envelope(
                body_of(
                    claims(
                        k1,
                        checks={
                            "closed": True,
                            "sample_audit": True,
                            "replay": True,
                            "not_revoked": True,
                        },
                    )
                ),
                k1,
            ),
            trust,
            exp,
            "refused",
        ),
    }
    payload = {
        name: {
            "doc": d,
            "trust": t,
            "expected": {
                "organization": e["organization"],
                "job_id": e["job_id"],
                "scope": e["scope"],
            },
        }
        for name, (d, t, e, _) in cases.items()
    }
    ts = json.loads(
        subprocess.run(
            ["node", str(ROOT / "research/validation/r13_verify.mjs")],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=True,
            cwd=ROOT,
        ).stdout
    )
    rows, bad = [], []
    for name, (d, t, e, want) in cases.items():
        py = python_verdict(d, t, e)
        rows.append({"case": name, "expected": want, "python": py, "typescript": ts[name]})
        if py != want or ts[name] != want:
            bad.append(name)
    # The signer must refuse to sign with a key that is not active (rotation / revocation).
    signer_refusals = {}
    for state in ("retired", "revoked"):
        try:
            attestations.sign(
                {k: v for k, v in claims(k1).items() if k not in ("key_id", "schema_version")},
                k1,
                attestations.Registry.model_validate(registry(("org-a", k1, state))),
            )
            signer_refusals[state] = "SIGNED"
        except ValueError:
            signer_refusals[state] = "refused"
    # Does the signer refuse a self-contradictory claim set? (defence in depth, not a security boundary)
    try:
        attestations.sign(
            {
                k: v
                for k, v in claims(
                    k1,
                    checks={"closed": True, "contract": False, "replay": True, "not_revoked": True},
                ).items()
                if k not in ("key_id", "schema_version")
            },
            k1,
            attestations.Registry.model_validate(trust),
        )
        signer_contradiction = "SIGNED"
    except ValueError:
        signer_contradiction = "refused"
    out = {
        "cases": rows,
        "disagreements": bad,
        "signer_refuses_inactive_key": signer_refusals,
        "signer_on_contradictory_claims": signer_contradiction,
    }
    pathlib.Path(__file__).with_name("r13_results.json").write_text(
        json.dumps(out, indent=1), encoding="utf-8"
    )
    for r in rows:
        flag = "" if r["case"] not in bad else "   <-- ECART"
        print(
            f"{r['case']:30} attendu={r['expected']:20} py={r['python']:20} ts={r['typescript']}{flag}"
        )
    print("signer inactive:", signer_refusals, "| signer contradiction:", signer_contradiction)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
