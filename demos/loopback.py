"""Disposable loopback HTTP server, isolated test tenant and scoped credentials."""

from contextlib import ExitStack, contextmanager
from os import environ
from socket import socket
from threading import Thread
from time import sleep
from uuid import uuid4

import uvicorn
from sqlalchemy.engine import make_url


def test_database():
    if not environ.get("TEST_DATABASE_URL"):
        raise ValueError("Set TEST_DATABASE_URL to a loopback PostgreSQL database ending in _test")
    url = make_url(environ["TEST_DATABASE_URL"])
    if (
        url.get_backend_name() != "postgresql"
        or url.host not in ("127.0.0.1", "localhost", "::1")
        or not (url.database or "").endswith("_test")
        or any(
            k.lower() in {"host", "hostaddr", "port", "dbname", "service", "servicefile"}
            for k in url.query
        )
    ):
        raise ValueError("A local PostgreSQL _test database is required")
    return url


@contextmanager
def local_server():
    url = test_database()
    environ["DATABASE_URL"] = environ["TEST_DATABASE_URL"]
    from backend.core import engine
    from backend.main import app

    if engine.url != url:
        raise ValueError("The engine was already bound to another database")
    with socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(300):
                if server.started:
                    break
                sleep(0.02)
            else:
                raise RuntimeError("API did not start")
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(10)


@contextmanager
def local_suite():
    with local_server() as endpoint, ExitStack() as stack:
        from backend.core import issue, revoke
        from sdk.python.ais_client import Client

        org = "local_" + uuid4().hex

        def provision(role):
            kid, key = issue(org, role, ("coverage", "contracts", "economics"))
            stack.callback(revoke, kid)
            return stack.enter_context(Client(endpoint, key, timeout=60))

        yield provision("manager"), provision("agent"), provision("observer")
