"""Real loopback HTTP round trips to an isolated tenant on a dedicated test database."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from threading import Thread
from uuid import uuid4

import uvicorn
from sqlalchemy.engine import make_url


def main():
    url = os.environ["TEST_DATABASE_URL"]
    if not (make_url(url).database or "").endswith("_test"):
        raise ValueError("Dedicated test DB required")
    os.environ["DATABASE_URL"] = url
    from backend.core import issue, revoke
    from backend.main import app

    expected = json.loads(Path(__file__).with_name("invoices.json").read_text(encoding="utf-8"))
    org = uuid4().hex
    issued = []
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        cfg = uvicorn.Config(app, log_level="error", access_log=False)
        server = uvicorn.Server(cfg)
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.025)
            else:
                raise RuntimeError("API did not start")
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR", "HOME", "USERPROFILE"}
            }
            env.update(
                AIS_API_URL=f"http://127.0.0.1:{sock.getsockname()[1]}",
                PYTHONPATH=str(Path("sdk/python").resolve()),
                PYTHONUTF8="1",
            )
            for role in ("manager", "agent", "observer"):
                kid, key = issue(org, role)
                issued.append(kid)
                env["AIS_" + role.upper() + "_KEY"] = key
            subprocess.run(
                ["node", "research/integration/blocks.mjs"], env=env, check=True, timeout=30
            )
            for cmd in (
                [sys.executable, "sdk/python/examples/invoices.py"],
                ["node", "sdk/typescript/examples/invoices.mjs"],
            ):
                output = subprocess.check_output(cmd, env=env, timeout=45)
                result = json.loads(output)
                if result != expected:
                    raise RuntimeError(f"Unexpected result from {cmd[1]}: {result}")
                print(cmd[1], json.dumps(result))
        finally:
            server.should_exit = True
            thread.join(10)
            for kid in issued:
                revoke(kid)


if __name__ == "__main__":
    main()
