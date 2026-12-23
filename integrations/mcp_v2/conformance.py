"""Run the upstream fixture only. Never send these probes to an AIS service."""

import hashlib
import json
import pathlib
import socket
import subprocess
import sys
import time
import zipfile

root = pathlib.Path(__file__).resolve().parents[2]
work = root / ".local/t65"
sdk = work / "sdk.zip"


def run():
    if (
        hashlib.sha256(sdk.read_bytes()).hexdigest()
        != "5c913c1986372e184b42c71e73e9858e00ea300cddbd9059ebe8ba6ff8124191"
    ):
        raise ValueError("unexpected SDK source")
    with zipfile.ZipFile(sdk) as z:
        target = work / "mcp_everything_server"
        target.mkdir(exist_ok=True)
        for file in ("__init__.py", "__main__.py", "server.py"):
            (target / file).write_bytes(
                z.read(
                    "python-sdk-2.3.0/examples/servers/everything-server/mcp_everything_server/"
                    + file
                )
            )
    cli = work / "node_modules/@modelcontextprotocol/conformance"
    if json.loads((cli / "package.json").read_text())["version"] != "0.2.0-alpha.12":
        raise ValueError("wrong CLI")
    node = root / ".local/t64-mcp/node_modules/node-win-x64/bin/node.exe"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with (work / "fixture.log").open("w") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "mcp_everything_server", "--port", str(port)],
            cwd=work,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(150):
                if proc.poll() is not None:
                    raise RuntimeError("fixture failed")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError()
            exits = []
            for version in ("2026-07-28", "2025-11-25"):
                with (work / (version + ".log")).open("w") as output:
                    cp = subprocess.run(
                        [
                            str(node),
                            str(cli / "dist/index.js"),
                            "server",
                            "--url",
                            f"http://127.0.0.1:{port}/mcp",
                            "--requirements",
                            version,
                            "-o",
                            str(work / version),
                        ],
                        cwd=work,
                        stdout=output,
                        stderr=subprocess.STDOUT,
                        timeout=420,
                        check=False,
                    )
                    exits.append(cp.returncode)
                    print(version, cp.returncode, flush=True)
            return int(any(exits))
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(run())
