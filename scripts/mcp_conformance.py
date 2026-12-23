"""Run official transport scenarios on an isolated loopback test fixture."""

import secrets
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from integrations.remote import gateway
from tests.api.test_remote import bridge


def fixture(**config):
    app = gateway(**config)

    async def with_headers(scope, receive, send):
        if scope["type"] == "http":
            headers = [
                (k, v) for k, v in scope["headers"] if k not in (b"authorization", b"origin")
            ]
            headers += [
                (b"authorization", ("Bearer " + config["token"]).encode()),
                (b"origin", config["origin"].encode()),
            ]
            scope = dict(scope, headers=headers)
        await app(scope, receive, send)

    return with_headers


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / ".local/t64-mcp"
    cli = root / "node_modules/@modelcontextprotocol/conformance/dist/index.js"
    with (
        patch("tests.api.test_remote.gateway", fixture),
        bridge(
            api_url="http://127.0.0.1:1",
            api_key="fixture",
            token=secrets.token_urlsafe(32),
            role="manager",
            product="verify",
        ) as origin,
    ):
        for scenario in ("server-initialize", "ping"):
            with tempfile.TemporaryFile() as output:
                result = subprocess.run(
                    [
                        str(root / "node_modules/node-win-x64/bin/node.exe")
                        if (root / "node_modules/node-win-x64/bin/node.exe").exists()
                        else "node",
                        str(cli),
                        "server",
                        "--url",
                        origin + "/mcp",
                        "--spec-version",
                        "2025-11-25",
                        "--scenario",
                        scenario,
                    ],
                    cwd=root,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    timeout=40,
                    check=False,
                )
                output.seek(0)
                print(output.read().decode(errors="replace"))
                result.check_returncode()
