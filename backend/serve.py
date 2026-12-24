"""Container startup. Migrations run first unless AIS_MIGRATE=0, for a login that cannot run them.

Hosts without a persistent disk: give the active signing key as AIS_SIGNING_KEY_PEM (a secret) and it is
written, owner-only, into AIS_SIGNING_KEY_DIR before the API starts. PORT, when the host sets it, is used.
"""

import os
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL


def configure():
    given = os.getenv("DATABASE_URL", "")
    # Managed hosts hand out postgres:// or postgresql:// addresses; the API uses the psycopg 3 driver.
    for scheme in ("postgres://", "postgresql://"):
        if given.startswith(scheme):
            os.environ["DATABASE_URL"] = "postgresql+psycopg://" + given[len(scheme) :]
    if not os.getenv("DATABASE_URL"):
        file = os.getenv("AIS_DB_PASSWORD_FILE")
        password = Path(file).read_text().strip() if file else os.environ.pop("AIS_DB_PASSWORD")
        if not password:
            raise SystemExit("empty database password")
        os.environ["DATABASE_URL"] = URL.create(
            "postgresql+psycopg",
            username=os.getenv("AIS_DB_USER", "suite"),
            password=password,
            host=os.getenv("AIS_DB_HOST", "db"),
            database="suite",
        ).render_as_string(hide_password=False)


def restore_signing_key():
    """Write the PEM given in AIS_SIGNING_KEY_PEM as <kid>.pem in the private key directory."""
    pem = os.environ.pop("AIS_SIGNING_KEY_PEM", "").strip()
    if not pem:
        return None
    from hashlib import sha256

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    folder = os.getenv("AIS_SIGNING_KEY_DIR")
    if not folder or not Path(folder).is_absolute():
        raise SystemExit("AIS_SIGNING_KEY_PEM needs an absolute AIS_SIGNING_KEY_DIR")
    key = load_pem_private_key(pem.encode(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("AIS_SIGNING_KEY_PEM must be an Ed25519 private key")
    kid = sha256(key.public_key().public_bytes_raw()).hexdigest()
    directory = Path(folder)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != "nt":
        directory.chmod(0o700)
    target = directory / (kid + ".pem")
    if not target.exists():
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as out:
            out.write(pem + "\n")
    return kid


def port():
    value = int(os.getenv("PORT", "8000"))
    if not 1 <= value <= 65535:
        raise SystemExit("PORT must be between 1 and 65535")
    return value


if __name__ == "__main__":
    configure()
    restore_signing_key()
    if os.getenv("AIS_MIGRATE", "1") != "0":
        command.upgrade(Config("alembic.ini"), "head")
    # Python runs on one core per process. Each process holds up to 15 database connections.
    workers = int(os.getenv("AIS_WORKERS", "1"))
    if not 1 <= workers <= 64:
        raise SystemExit("AIS_WORKERS must be between 1 and 64")
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=port(),
        access_log=False,
        workers=workers,
        timeout_graceful_shutdown=20,
    )
