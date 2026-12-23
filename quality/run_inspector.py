import json
import os
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from uuid import uuid4

from demos.loopback import local_server

ROOT = Path(__file__).resolve().parents[1]
CLI = (
    ROOT
    / "quality/inspector/node_modules/@modelcontextprotocol/inspector/clients/launcher/build/index.js"
)


def inspect_profile(base, node, product, tool, parameters, key):
    env = {
        name: value
        for name, value in os.environ.items()
        if name.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LD_LIBRARY_PATH"}
    }
    env.update(
        AIS_API_URL=base,
        AIS_API_KEY=key,
        PYTHONPATH=str(ROOT / "sdk/python"),
        PYTHONUTF8="1",
        MCP_INSPECTOR_SECRET_STORE="memory",
        MCP_STORAGE_DIR=str(ROOT / ".local/quality/inspector-session"),
    )
    if Path(node).is_file():
        env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", suffix=".json", delete_on_close=False
    ) as config:
        json.dump(
            {
                "mcpServers": {
                    "ais": {
                        "command": sys.executable,
                        "args": ["-m", "ais_client.mcp"],
                        "env": {
                            k: env[k]
                            for k in ("AIS_API_URL", "AIS_API_KEY", "PYTHONPATH", "PYTHONUTF8")
                        },
                    }
                }
            },
            config,
        )
        config.close()
        command = [
            node,
            str(CLI),
            "--cli",
            "--config",
            config.name,
            "--server",
            "ais",
            "--format",
            "json",
        ]

        def invoke(*args):
            start = perf_counter()
            result = subprocess.run(
                [*command, *args],
                env=env,
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
                check=False,
            )
            if result.returncode:
                raise RuntimeError(
                    f"{product}: " + result.stderr.replace(key, "[filtered]")[-3000:]
                )
            reply = json.loads(result.stdout)
            return reply.get("result", reply), round((perf_counter() - start) * 1000, 3)

        discovered, list_ms = invoke("--method", "tools/list", "--strict")
        names = {entry["name"] for entry in discovered["tools"]}
        assert tool in names
        pairs = [
            f"{k}=" + (v if isinstance(v, str) else json.dumps(v, separators=(",", ":")))
            for k, v in parameters.items()
        ]
        called, call_ms = invoke(
            "--method", "tools/call", "--tool-name", tool, "--tool-arg", *pairs
        )
        assert not called.get("isError"), product
        return {
            "tools": sorted(names),
            "called": tool,
            "list_ms": list_ms,
            "call_ms": call_ms,
            "result": called.get("structuredContent", {}),
        }


def main():
    portable = ROOT / ".local/quality/node-v24.24.0-win-x64/node.exe"
    node = str(portable) if portable.is_file() else "node"
    if not CLI.is_file():
        raise RuntimeError("Install the locked Inspector package first")
    results = {}
    with local_server() as base:
        from backend.core import issue, revoke
        from tests.api.test_six_profiles import PROFILES, profile_arguments

        for product, tool in PROFILES.items():
            with ExitStack() as stack:
                org = uuid4().hex

                def credential(role, org=org, product=product, stack=stack):
                    kid, key = issue(org, role, [product])
                    stack.callback(revoke, kid)
                    return kid, key

                _, key = credential("manager")
                args = profile_arguments(product, credential)
                if product == "audit":
                    tool = "ais_audit_reevaluation_plan"
                    args = {
                        "request_id": "inspector",
                        "cap_ppm": 200000,
                        "strata": {
                            "new": {
                                "mass_ppm": 1000000,
                                "fresh_target_ppm": 100000,
                                "cost_micros": 4,
                            }
                        },
                    }
                report = inspect_profile(base, node, product, tool, args, key)
                assert set(report["tools"]).intersection(PROFILES.values()) == {PROFILES[product]}
                if product == "audit":
                    result = report["result"]["result"]
                    assert result["selected"] == ["new"] and result["cost_micros"] == 4
                    assert result["authorizes_action"] is False
                # Retain discovery, timing and success without tenant or key identifiers.
                results[product] = {k: v for k, v in report.items() if k != "result"}
                results[product]["success"] = True
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
