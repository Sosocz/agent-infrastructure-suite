from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def public(db, monkeypatch):
    from backend import public_rate
    from backend.main import app

    monkeypatch.setenv("AIS_AUTH_PEER_PER_10S", "2")
    monkeypatch.setenv("AIS_AUTH_TOTAL_PER_10S", "100000")
    with TestClient(app, client=(uuid4().hex, 4000)) as client:
        yield client, public_rate


def test_before_parse_and_password(public, monkeypatch):
    from backend import accounts

    client, rate = public
    monkeypatch.setattr(accounts, "hash_password", lambda *a: pytest.fail("unexpected hash"))
    assert client.post("/v1/account/login", content=b"{").status_code == 422
    assert (
        client.post("/v1/account/verify-email", content=b"x" * (rate.MAX_BYTES + 1)).status_code
        == 413
    )
    for op in ("signup", "login", "verify-email", "password"):
        response = client.post(
            "/v1/account/" + op,
            headers={"X-Forwarded-For": "203.0.113.1"},
            json={
                "email": "dev@example.test",
                "password": "testing password",
                "organization": "test",
            },
        )
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "10"
        assert response.json() == {"detail": "auth_rate_limited"}
    assert client.get("/v1/health").status_code == 200


def test_concurrent_auth_attempts(public, monkeypatch):
    client, rate = public
    with rate.engine.connect() as conn:
        epoch = rate.window(conn)
    monkeypatch.setattr(rate, "window", lambda conn: epoch)

    def attempt(_):
        return client.post("/v1/account/login", json={}).status_code

    with ThreadPoolExecutor(8) as pool:
        assert sorted(pool.map(attempt, range(12))) == [422] * 2 + [429] * 10
    monkeypatch.setattr(rate, "window", lambda conn: epoch + 1)
    assert attempt(0) == 422


@pytest.mark.parametrize("value", ["0", "-1", "bad", "1000001"])
def test_invalid_public_limit(public, monkeypatch, value):
    monkeypatch.setenv("AIS_AUTH_TOTAL_PER_10S", value)
    assert public[0].post("/v1/account/login", json={}).status_code == 503
