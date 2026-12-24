"""Startup restores the signing key from a secret on hosts without a persistent disk."""

import os
import stat
from hashlib import sha256

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from backend import issuers, serve


def pem(key):
    return key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode()


def test_the_key_is_written_private_under_its_kid_and_the_secret_leaves_the_environment(
    tmp_path, monkeypatch
):
    key = Ed25519PrivateKey.generate()
    kid = sha256(key.public_key().public_bytes_raw()).hexdigest()
    folder = tmp_path / "keys"
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(folder))
    monkeypatch.setenv("AIS_SIGNING_KEY_PEM", pem(key))
    assert serve.restore_signing_key() == kid
    assert "AIS_SIGNING_KEY_PEM" not in os.environ
    # The issuer accepts the folder and finds the key under the kid the registry stores.
    assert issuers.location(kid).read_text().startswith("-----BEGIN PRIVATE KEY-----")
    if os.name != "nt":
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
        assert stat.S_IMODE(issuers.location(kid).stat().st_mode) == 0o600
    # A restart with the same secret keeps the file as it is.
    monkeypatch.setenv("AIS_SIGNING_KEY_PEM", pem(key))
    assert serve.restore_signing_key() == kid


def test_nothing_happens_without_the_secret(tmp_path, monkeypatch):
    monkeypatch.delenv("AIS_SIGNING_KEY_PEM", raising=False)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(tmp_path / "keys"))
    assert serve.restore_signing_key() is None
    assert not (tmp_path / "keys").exists()


def test_a_relative_folder_or_another_key_type_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", "keys")
    monkeypatch.setenv("AIS_SIGNING_KEY_PEM", pem(Ed25519PrivateKey.generate()))
    with pytest.raises(SystemExit):
        serve.restore_signing_key()
    from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, generate_private_key

    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(tmp_path / "keys"))
    monkeypatch.setenv("AIS_SIGNING_KEY_PEM", pem(generate_private_key(SECP256R1())))
    with pytest.raises(SystemExit):
        serve.restore_signing_key()


def test_the_host_port_is_used_when_given(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    assert serve.port() == 8000
    monkeypatch.setenv("PORT", "10000")
    assert serve.port() == 10000
    monkeypatch.setenv("PORT", "0")
    with pytest.raises(SystemExit):
        serve.port()


def test_a_managed_host_address_gets_the_psycopg_driver(monkeypatch):
    for given in ("postgres://u:p@h/db?sslmode=require", "postgresql://u:p@h/db?sslmode=require"):
        monkeypatch.setenv("DATABASE_URL", given)
        serve.configure()
        assert os.environ["DATABASE_URL"] == "postgresql+psycopg://u:p@h/db?sslmode=require"
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@h/db")
    serve.configure()
    assert os.environ["DATABASE_URL"] == "postgresql+psycopg://u:p@h/db"
