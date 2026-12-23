"""Input that used to reach PostgreSQL, the event loop or the connection pool unchecked."""

import asyncio
import hashlib
import json
from base64 import b64encode
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text


class Caller:
    def __init__(self, client, key):
        self.client, self.headers = client, {"X-API-Key": key}


@pytest.fixture
def raw(db):
    from backend.core import issue
    from backend.main import app

    with TestClient(app) as client:
        yield Caller(client, issue(uuid4().hex, "manager", None)[1])


FREE_TEXT = [
    ("/v1/failures", {"task": "t", "cause": "a\x00b", "environment": "e", "agent": "a"}),
    ("/v1/jobs", {"name": "a\x00b"}),
    ("/v1/experiments", {"hypothesis": "a\x00b"}),
    ("/v1/jobs", {"name": "a\ud800b"}),
    ("/v1/jobs", {"na\x00me": "x"}),
]


@pytest.mark.parametrize("path,body", FREE_TEXT)
def test_text_the_database_cannot_store_is_refused(raw, path, body):
    reply = raw.client.post(
        path,
        content=json.dumps(body),  # json.dumps escapes both characters
        headers={**raw.headers, "Content-Type": "application/json"},
    )
    assert (reply.status_code, reply.json()) == (422, {"detail": "invalid_text"})


def test_harmless_escapes_still_pass(raw):
    # Text that merely looks like an escape, and a real surrogate pair.
    for name in (r'{"name":"C:\\u0000"}', r'{"name":"\ud83d\ude00"}'):
        reply = raw.client.post(
            "/v1/jobs", content=name, headers={**raw.headers, "Content-Type": "application/json"}
        )
        assert reply.json().get("detail") != "invalid_text"


@pytest.mark.parametrize("path", ["/v1/jobs/a%00b", "/v1/failures?environment=%00"])
def test_nul_in_an_address_is_refused(raw, path):
    assert raw.client.get(path, headers=raw.headers).status_code == 422


def test_answers_are_never_stored_by_a_shared_cache(raw):
    for headers, status in ((raw.headers, 200), ({}, 401)):
        reply = raw.client.get("/v1/jobs", headers=headers)
        assert reply.status_code == status
        assert reply.headers["cache-control"] == "no-store"
        assert reply.headers["x-content-type-options"] == "nosniff"


def test_encodings_accepted_before_still_are(raw):
    kind = {**raw.headers, "Content-Type": "application/json"}
    body = '{"name":"é","items":{"a":1}}'
    for encoding in ("utf-8", "utf-8-sig", "utf-16"):
        reply = raw.client.post("/v1/jobs", content=body.encode(encoding), headers=kind)
        assert reply.status_code == 200, (encoding, reply.text)
    lone = b'{"name":"\xed\xa0\x80","items":{"a":1}}'  # a surrogate in raw bytes
    assert raw.client.post("/v1/jobs", content=lone, headers=kind).status_code == 422


def test_large_body_needs_a_live_credential_before_it_is_parsed(raw, monkeypatch):
    from backend import main

    parsed, loads = [], main.json.loads
    monkeypatch.setattr(main.json, "loads", lambda d, **k: parsed.append(len(d)) or loads(d, **k))
    body = b"[" + b"0," * 50_000 + b"0]"
    for headers in ({}, {"X-API-Key": "ais_unknown"}, {"Authorization": "Bearer ais_sess_no"}):
        reply = raw.client.post(
            "/v1/jobs", content=body, headers={**headers, "Content-Type": "application/json"}
        )
        assert reply.status_code == 401
    assert not parsed
    reply = raw.client.post(
        "/v1/jobs", content=body, headers={**raw.headers, "Content-Type": "application/json"}
    )
    assert reply.status_code == 422 and parsed


def test_slow_streams_hold_no_database_connection(raw):
    """Forty unfinished uploads by one customer leave every connection to the others."""
    import httpx

    from backend.core import engine
    from backend.main import app

    async def scenario():
        go, all_waiting, waiting = asyncio.Event(), asyncio.Event(), []

        async def slow():
            yield b"abc"
            waiting.append(1)
            if len(waiting) == 40:
                all_waiting.set()
            await go.wait()
            yield b"def"

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            uploads = [
                asyncio.create_task(
                    client.post(
                        "/v1/datasets/fingerprint-stream", content=slow(), headers=raw.headers
                    )
                )
                for _ in range(40)
            ]
            # Not a delay: if an upload kept its connection, only fifteen would ever get here.
            await asyncio.wait_for(all_waiting.wait(), 120)
            held = engine.pool.checkedout()
            other = await asyncio.wait_for(client.get("/v1/ready"), 5)
            go.set()
            return held, other, await asyncio.gather(*uploads)

    held, other, done = asyncio.run(scenario())
    assert held == 0 and other.status_code == 200
    assert {r.json()["sha256"] for r in done} == {hashlib.sha256(b"abcdef").hexdigest()}


def test_old_password_hashes_still_open_and_are_renewed(web, db):
    from backend import accounts
    from backend.core import engine
    from tests.api.test_accounts import PASSWORD, signup

    assert accounts.SCRYPT["n"] * accounts.SCRYPT["p"] >= 2**14 * 5  # OWASP minimum at r=8
    email = signup(web)[0]
    salt = b"s" * 16
    weak = hashlib.scrypt(PASSWORD.encode(), salt=salt, dklen=32, n=2**14, r=8, p=1)
    stored = f"scrypt$16384$8$1${b64encode(salt).decode()}${b64encode(weak).decode()}"
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE users SET password_hash=:h WHERE email=:e"), {"h": stored, "e": email}
        )
    web("POST", "account/login", {"email": email, "password": "another password"}, code=401)
    web("POST", "account/login", {"email": email, "password": PASSWORD})
    with engine.connect() as conn:
        now = conn.scalar(text("SELECT password_hash FROM users WHERE email=:e"), {"e": email})
    assert now.startswith("scrypt$16384$8$5$")
    web("POST", "account/login", {"email": email, "password": PASSWORD})
