import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url


@pytest.fixture(scope="session")
def db():
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url or not make_url(url).database.endswith("_test"):
        pytest.fail("Set TEST_DATABASE_URL to a dedicated PostgreSQL database ending in _test")
    os.environ["DATABASE_URL"] = url
    # Every test shares one client address; test_public_rate.py sets the limits it studies.
    os.environ.setdefault("AIS_AUTH_PEER_PER_10S", "100000")
    os.environ.setdefault("AIS_AUTH_TOTAL_PER_10S", "100000")
    command.upgrade(Config("alembic.ini"), "head")
    from backend.core import engine

    return engine


@pytest.fixture
def api(db):
    from backend.core import issue
    from backend.main import app

    with TestClient(app) as client:
        org = uuid4().hex
        keys = {}

        def request(method, path, body=None, role="manager", tenant=org, modules=None, code=200):
            key = (role, tenant, modules)
            if role and key not in keys:
                keys[key] = issue(tenant, role, modules)[1]
            response = client.request(
                method, "/v1/" + path, json=body, headers={"X-API-Key": keys[key]} if role else {}
            )
            assert response.status_code == code, (path, response.text)
            return response.json()

        request.org = org
        yield request
