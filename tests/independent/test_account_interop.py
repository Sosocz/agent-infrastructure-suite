"""Cross SDK account changes against one ephemeral HTTP listener and real PostgreSQL."""

import json
import os
import secrets
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from ais_client import AccountClient, APIError

from demos.loopback import local_server

ROOT = Path(__file__).resolve().parents[2]


def test_python_node_membership_and_session_revocation(db, monkeypatch, tmp_path):
    from backend.issuers import manage

    node = shutil.which("node")
    if not node or not (ROOT / "sdk/typescript/dist/index.js").is_file():
        pytest.skip("Requires Node and a built SDK")
    if db.url.host not in ("127.0.0.1", "localhost", "::1"):
        pytest.skip("Loopback integration only")
    monkeypatch.setenv("AIS_DEV_MODE", "1")
    monkeypatch.setenv("AIS_MAIL_BACKEND", "disabled")
    keys = tmp_path / "issuer"
    keys.mkdir(mode=0o700)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(keys))
    monkeypatch.setenv("AIS_SIGNING_RING", uuid4().hex)
    with db.begin() as conn:
        manage(conn, "init")
    email, guest = (uuid4().hex + "@example.test" for _ in range(2))
    password, replacement = (secrets.token_urlsafe(24) for _ in range(2))
    with (
        local_server() as url,
        AccountClient(url) as owner,
        AccountClient(url) as member,
    ):
        first = owner.signup(email, password, "Interop")
        second = member.signup(guest, secrets.token_urlsafe(24), "Guest")
        owner.verify_email(first["email_verification"]["token"])
        member.verify_email(second["email_verification"]["token"])
        org = first["organization"]["id"]
        invite = owner.invite(org, guest, "viewer")
        assert member.accept_invitation(invite["invitation"]["token"])["role"] == "viewer"
        registry = owner.trust(org)
        assert [key["organization"] for key in registry["keys"]] == [org]
        request = {
            "url": url,
            "email": email,
            "password": password,
            "replacement": replacement,
            "org": org,
            "user": second["user"]["id"],
            "registry": registry,
        }
        # Keep credentials off the command line and pass no database credentials to Node.
        result = subprocess.run(
            [node, str(Path(__file__).with_name("account.mjs"))],
            input=json.dumps(request),
            check=False,
            text=True,
            capture_output=True,
            timeout=30,
            env={
                k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR"}
            },
        )
        assert result.returncode == 0, result.stderr
        with pytest.raises(APIError) as revoked:
            owner.me()
        assert revoked.value.status == 401
        with pytest.raises(APIError) as hidden:
            member.trust(org)
        assert hidden.value.status == 404
        owner.login(email, replacement)
        assert [m["user_id"] for m in owner.members(org)] == [first["user"]["id"]]
        owner.logout()
        member.logout()


def test_console_action_atomic_mission(db, monkeypatch):
    node = shutil.which("node")
    if not node or not (ROOT / "sdk/typescript/dist/index.js").is_file():
        pytest.skip("Requires Node and a built SDK")
    if db.url.host not in ("127.0.0.1", "localhost", "::1"):
        pytest.skip("Loopback integration only")
    monkeypatch.setenv("AIS_DEV_MODE", "1")
    monkeypatch.setenv("AIS_MAIL_BACKEND", "disabled")
    with local_server() as url:
        env = {k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR"}}
        result = subprocess.run(
            [node, str(Path(__file__).with_name("mission.mjs"))],
            check=False,
            text=True,
            capture_output=True,
            timeout=30,
            env=env | {"AIS_API_URL": url},
        )
        assert result.returncode == 0, result.stderr
