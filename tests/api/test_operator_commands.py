"""Commands a private pilot needs because it has no mail provider, and the API's answer when the database goes."""

import os
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from tests.api.test_accounts import PASSWORD, signup


def test_operator_delivers_an_invitation(web, db, monkeypatch):
    from backend import admin

    _, owner, org = signup(web)
    guest, session, _ = signup(web, "Elsewhere")
    monkeypatch.setenv("AIS_DEV_MODE", "0")
    web("POST", f"orgs/{org}/invitations", {"email": guest, "role": "developer"}, session=owner)
    first = admin.run(["invitation-code", guest.upper(), org])
    second = admin.run(["invitation-code", guest, org])
    assert first["role"] == "developer" and first["code"] != second["code"]
    accept = "account/invitations/accept"
    web("POST", accept, {"token": first["code"]}, session=session, code=400)
    # The code belongs to one address: another account cannot use it.
    web("POST", accept, {"token": second["code"]}, session=owner, code=403)
    web("POST", accept, {"token": second["code"]}, session=session)
    assert guest in str(web("GET", f"orgs/{org}/members", session=session))
    for email, target in ((guest, org), (guest, "org_unknown"), ("nobody@example.test", org)):
        with pytest.raises(ValueError, match="no_pending_invitation"):
            admin.run(["invitation-code", email, target])


def test_operator_resets_a_password(web, db):
    from backend import admin

    email, session, _ = signup(web)
    out = admin.run(["reset-password", email.upper()])
    assert out["sessions_closed"] == 1
    web("GET", "account/me", session=session, code=401)
    web("POST", "account/login", {"email": email, "password": PASSWORD}, code=401)
    login = {"email": email, "password": out["temporary_password"]}
    assert web("POST", "account/login", login)["session_token"]
    with pytest.raises(ValueError, match="unknown_account"):
        admin.run(["reset-password", f"{uuid4().hex}@example.test"])


def test_lost_database_answers_503(web, monkeypatch):
    from backend import core

    _, session, _ = signup(web)

    class Gone:
        def __getattr__(self, name):
            raise OperationalError(
                "private statement", {"email": "private"}, Exception("private host")
            )

    from backend import accounts

    monkeypatch.setattr(accounts, "engine", Gone())
    monkeypatch.setattr(core, "engine", Gone())
    body = web("GET", "account/me", session=session, code=503)
    assert body == {"detail": "database_unavailable"}


def test_serve_builds_the_address_from_a_secret_file(tmp_path, monkeypatch):
    from sqlalchemy.engine import make_url

    from backend import serve

    awkward = "p@ss/w:rd%"
    secret = tmp_path / "password"
    secret.write_text(awkward + "\n")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("AIS_DB_PASSWORD_FILE", str(secret))
    monkeypatch.setenv("AIS_DB_USER", "ais_runtime")
    monkeypatch.setenv("AIS_DB_HOST", "elsewhere")
    serve.configure()
    url = make_url(os.environ["DATABASE_URL"])
    assert (url.username, url.password, url.host) == ("ais_runtime", awkward, "elsewhere")
    monkeypatch.delenv("DATABASE_URL")
    secret.write_text("\n")
    with pytest.raises(SystemExit, match="empty"):
        serve.configure()
