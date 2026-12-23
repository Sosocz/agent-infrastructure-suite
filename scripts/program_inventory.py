"""Refresh the static AIS program inventory. Run as a module with sdk/python on PYTHONPATH."""

import ast
import json
import re
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path

from ais_client.mcp import TOOLS, describe_grants

from backend.billing import CAPABILITIES

ROOT = Path(__file__).resolve().parents[1]
OUT = "research/program/inventory.json"


def inspect_checkout():
    files = (
        subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT)
        .decode("utf-8")
        .split(chr(0))
    )
    inventory, symbols, tests, skipped = {}, {}, {}, []
    for name in sorted(set(files) - {"", OUT}):
        path = ROOT / name
        if name.startswith((".codex/", ".claude/", "coord/")) or name == ".mcp.json":
            continue
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            skipped.append(name)
            continue
        data = path.read_bytes()
        inventory[name] = sha256(data).hexdigest()
        if path.suffix == ".py":
            try:
                tree = ast.parse(data, filename=name)
            except (ValueError, SyntaxError):
                skipped.append(name)
                continue
            names = []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names.append(node.name)
                    if isinstance(node, ast.ClassDef):
                        names.extend(
                            node.name + "." + m.name
                            for m in node.body
                            if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                        )
            symbols[name] = names
            if path.name.startswith("test_"):
                tests[name] = [s for s in names if s.split(".")[-1].startswith("test_")]
    historic = json.loads((ROOT / "research/integration/astra-c1/inventory.json").read_bytes())
    for entry in historic:
        entry["changed_since_inventory"] = [
            p for p, h in entry.pop("source_hashes").items() if inventory.get(p) != h
        ]
        entry["missing_files"] = [
            p
            for p in re.findall(
                r"(?:backend|tests|integrations|research|docs|sdk|scripts)/[\w/.-]+\.(?:py|md|json)\b",
                entry["existing_validation"] + " " + entry["existing_source"],
            )
            if p not in inventory
        ]
        entry["state_t73"] = entry.pop("state")
    schema = json.loads((ROOT / "schemas/openapi.json").read_bytes())
    operations = {
        method.upper() + " " + path: body["operationId"]
        for path, methods in schema["paths"].items()
        for method, body in methods.items()
        if isinstance(body, dict) and "operationId" in body
    }
    grants = {}
    for product in CAPABILITIES:
        for role in ("manager", "observer", "reader", "agent", "reviewer"):
            tools = describe_grants({"modules": [product], "role": role})
            if tools:
                grants[product + "/" + role] = sorted(t["name"] for t in tools)
    return {
        "counts": {
            "files": len(inventory),
            "python_parsed": len(symbols),
            "operations": len(operations),
            "tools": len(TOOLS),
            "t73": len(historic),
            "by_area": dict(Counter(p.split("/")[0] if "/" in p else "." for p in inventory)),
        },
        "skipped": skipped,
        "historic": historic,
        "openapi": operations,
        "mcp": sorted(TOOLS),
        "single_module_tools": grants,
        "test_definitions": tests,
        "python_symbols": {p: n for p, n in symbols.items() if p not in tests},
        "sha256": inventory,
    }


if __name__ == "__main__":
    report = inspect_checkout()
    (ROOT / OUT).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(report["counts"], report["skipped"])
    print(
        [
            (entry["capability"], entry["missing_files"])
            for entry in report["historic"]
            if entry["missing_files"]
        ]
    )
