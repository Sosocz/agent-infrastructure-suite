"""Opt-in platform issuer. Only public metadata goes into PostgreSQL."""

import os
import re
from hashlib import sha256
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    load_pem_private_key,
)
from sqlalchemy import text

from backend.attestations import Registry


def configured():
    return bool(os.getenv("AIS_SIGNING_KEY_DIR"))


def ring():
    value = os.getenv("AIS_SIGNING_RING", "platform")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", value):
        raise ValueError("invalid_signing_ring")
    return value


def location(kid):
    directory = Path(os.environ["AIS_SIGNING_KEY_DIR"])
    if (
        not directory.is_absolute()
        or not directory.is_dir()
        or not re.fullmatch("[0-9a-f]{64}", kid)
    ):
        raise ValueError("private_key_directory_required")
    if os.name != "nt" and directory.stat().st_mode & 0o077:
        raise ValueError("private_key_directory_must_be_private")
    return directory / (kid + ".pem")


def _save(kid, key):
    path = location(kid)
    with path.open("xb") as target:
        if os.name != "nt":
            os.fchmod(target.fileno(), 0o600)
        target.write(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))


def private(registry):
    keys = [key for key in registry.keys if key.state == "active"]
    if len(keys) != 1:
        raise ValueError("active_signer_required")
    return load_pem_private_key(location(keys[0].kid).read_bytes(), password=None)


def _lock(conn, write=False):
    function = "pg_advisory_xact_lock" if write else "pg_advisory_xact_lock_shared"
    conn.execute(
        text(f"SELECT {function}(hashtextextended(:label,0))"), {"label": "ais-issuer:" + ring()}
    )


def registry(conn, organization):
    # Every current tenant trusts the platform issuer. Historical keys are scoped to
    # tenants that already existed when the key was retired. No per-signup file edit.
    _lock(conn)
    rows = conn.execute(
        text("""SELECT o.id AS organization,k.public_key,k.state
        FROM organizations o JOIN issuer_keys k ON (k.ended_at IS NULL OR o.created_at<=k.ended_at)
        WHERE o.id=:org AND k.ring=:ring ORDER BY k.created_at,k.kid"""),
        {"org": organization, "ring": ring()},
    ).mappings()
    return Registry(keys=[dict(row) for row in rows])


def manage(conn, action, kid=None):
    if not configured():
        raise ValueError("key_directory_required")
    _lock(conn, True)
    scope = ring()
    if action == "revoke":
        row = conn.execute(
            text("""UPDATE issuer_keys SET state='revoked',
            ended_at=coalesce(ended_at,clock_timestamp()) WHERE ring=:ring AND kid=:kid
            RETURNING kid"""),
            {"ring": scope, "kid": kid},
        ).first()
        if not row:
            raise ValueError("unknown_issuer")
        return {"kid": kid, "state": "revoked"}
    known = conn.execute(
        text("SELECT count(*) FROM issuer_keys WHERE ring=:ring"), {"ring": scope}
    ).scalar_one()
    if action not in ("init", "rotate") or (action == "init") != (known == 0):
        raise ValueError("invalid_key_transition")
    if known >= 4096:
        raise ValueError("registry_capacity")
    key = Ed25519PrivateKey.generate()
    raw = key.public_key().public_bytes_raw()
    identifier = sha256(raw).hexdigest()
    conn.execute(
        text("""UPDATE issuer_keys SET state='retired',ended_at=clock_timestamp()
        WHERE ring=:ring AND state='active'"""),
        {"ring": scope},
    )
    conn.execute(
        text("""INSERT INTO issuer_keys(ring,kid,public_key,state)
        VALUES(:ring,:kid,:pub,'active')"""),
        {"ring": scope, "kid": identifier, "pub": raw.hex()},
    )
    _save(identifier, key)
    return {"kid": identifier, "public_key": raw.hex(), "state": "active"}
