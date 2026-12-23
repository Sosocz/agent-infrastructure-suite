"""Cross-client checks on loopback. Run after building the TypeScript SDK."""

import json
import os
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

from demos.loopback import local_server


def main():
    with local_server() as base, ExitStack() as stack:
        from backend.core import issue, revoke

        org = uuid4().hex

        def provision(role, modules):
            kid, key = issue(org, role, modules)
            stack.callback(revoke, kid)
            return key

        manager = provision("manager", ["verify", "independence", "topology"])
        observer = provision("observer", ["verify"])
        data = json.loads(
            subprocess.run(
                ["node", "research/integration/analysis.mjs"],
                text=True,
                input=json.dumps({"base": base, "manager": manager, "observer": observer}),
                capture_output=True,
                timeout=30,
                check=True,
            ).stdout
        )

        def rpc(key, requests):
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"}
            }
            env.update(
                AIS_API_URL=base,
                AIS_API_KEY=key,
                PYTHONPATH=str(Path("sdk/python").resolve()),
                PYTHONUTF8="1",
            )
            messages = [
                {
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "V6", "version": "1"},
                    },
                },
                {"method": "notifications/initialized"},
                {"method": "tools/list"},
            ]
            messages.extend(
                {"method": "tools/call", "params": {"name": op, "arguments": args}}
                for op, args in requests
            )
            wire = "".join(
                json.dumps({"jsonrpc": "2.0", **item, **({} if idx == 1 else {"id": idx})}) + "\n"
                for idx, item in enumerate(messages)
            )
            stdout = subprocess.run(
                [sys.executable, "-m", "ais_client.mcp"],
                input=wire,
                text=True,
                capture_output=True,
                env=env,
                check=True,
                timeout=30,
            ).stdout
            answers = [json.loads(line)["result"] for line in stdout.splitlines()]
            assert len(answers) == 2 + len(requests)
            tools = {x["name"] for x in answers[1]["tools"]}
            assert all(op in tools for op, _ in requests) and key not in stdout
            assert not any(x["isError"] for x in answers[2:])
            return [x["structuredContent"] for x in answers[2:]]

        job = data["job"]
        fact = {
            "item": "a",
            "seq": 3,
            "at_ms": 4,
            "scope": job["scope"],
            "kind": "applied",
            "binding_sha256": "a" * 64,
        }
        (applied,) = rpc(
            observer, [("ais_verify_runtime_observe", {"job_id": job["id"], "fact": fact})]
        )
        status, check, plan = rpc(
            manager,
            [
                ("ais_verify_runtime_status", {"job_id": job["id"], "item": "a"}),
                ("ais_independence_analyze", data["graph"]),
                ("ais_topology_solve", data["model"]),
            ],
        )
        assert status == applied and status["effect"] == "APPLIED"
        assert check == data["check"] and plan == data["plan"]
        print("TypeScript to MCP stdio: observed effect, graph and schedule matched")


if __name__ == "__main__":
    main()
