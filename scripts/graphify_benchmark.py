"""Paired local source lookups, no model inference or paid API calls."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tomllib
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research/program/graphify-t76.json"
GRAPH = ROOT / "graphify-out/graph.json"
CASES = {
    "facts_at": "backend/modules/signal.py",
    "recheck_feed": "backend/modules/signal.py",
    "observer_separation": "backend/modules/assurance.py",
    "analytical_bounds": "backend/engines/topology.py",
    "recheck_claims": "backend/modules/pulse.py",
}


def python_lookup(name):
    lines = []
    for folder in ("backend", "sdk/python", "integrations", "tests", "scripts"):
        for path in (ROOT / folder).rglob("*.py"):
            if path.resolve() != path or any(
                x.startswith(".") for x in path.relative_to(ROOT).parts
            ):
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if line.startswith("def " + name + "("):
                    lines.append(f"{path.relative_to(ROOT).as_posix()}:{n}:{line}")
    return "\n".join(lines)


def fingerprint():
    return sha256(GRAPH.read_bytes()).hexdigest()


async def run():
    import tiktoken
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    os.environ["TIKTOKEN_CACHE_DIR"] = str(ROOT / ".local/t76/encoding")
    enc = tiktoken.get_encoding("o200k_base")
    cfg = tomllib.loads((ROOT / ".codex/config.toml").read_text())["mcp_servers"]["ais-graphify"]
    proc = StdioServerParameters(command=cfg["command"], args=cfg["args"], cwd=cfg["cwd"])
    result = {"sha256": fingerprint(), "encoding": enc.name, "samples": []}
    baseline = "rg" if shutil.which("rg") and "--python" not in sys.argv else "python"
    start = perf_counter()
    async with stdio_client(proc) as streams, ClientSession(*streams) as session:
        await session.initialize()
        tools = {t.name for t in (await session.list_tools()).tools}
        assert set(cfg["enabled_tools"]) <= tools
        stats = await session.call_tool("graph_stats", {})
        assert not stats.is_error
        result["startup_ms"] = round((perf_counter() - start) * 1000, 3)
        result["tools"] = sorted(tools)
        for iteration in range(3):
            for i, (name, path) in enumerate(CASES.items()):
                row = {"symbol": name, "iteration": iteration}
                modes = [baseline, "mcp", "file"]
                offset = (i + iteration) % 3
                for mode in modes[offset:] + modes[:offset]:
                    start = perf_counter()
                    if mode == "mcp":
                        resp = await session.call_tool("get_node", {"label": name + "()"})
                        assert not resp.is_error
                        body = resp.content[0].text
                    elif mode == "python":
                        body = await asyncio.to_thread(python_lookup, name)
                    elif mode == "rg":
                        body = await asyncio.to_thread(
                            subprocess.check_output,
                            [
                                "rg",
                                "-n",
                                "--no-heading",
                                "--color",
                                "never",
                                "-g",
                                "*.py",
                                "^def " + name + "\\(",
                                "backend",
                                "sdk/python",
                                "integrations",
                                "tests",
                                "scripts",
                            ],
                            cwd=ROOT,
                            encoding="utf-8",
                        )
                        body = body.replace(chr(92), "/")
                    else:
                        body = (ROOT / path).read_text(encoding="utf-8")
                    ms = (perf_counter() - start) * 1000
                    lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
                    line = next(
                        k for k, l in enumerate(lines, 1) if l.startswith("def " + name + "(")
                    )
                    if mode == "mcp" and f"{path} L{line}" not in body:
                        raise ValueError(body[:300])
                    if mode == baseline and f"{path}:{line}:" not in body:
                        raise ValueError(body[:300])
                    row[mode] = {"ms": round(ms, 3), "tokens": len(enc.encode_ordinary(body))}
                result["samples"].append(row)
    if result["sha256"] != fingerprint():
        raise ValueError("graph changed during benchmark")
    result["summary"] = {
        m: {
            "median_ms": median(x[m]["ms"] for x in result["samples"]),
            "tokens": sum(x[m]["tokens"] for x in result["samples"]),
        }
        for m in ("file", baseline, "mcp")
    }
    print(result["startup_ms"], result["summary"])
    if "--write" in sys.argv:
        OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    asyncio.run(run())
