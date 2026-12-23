"""Render docs/api-reference.md from schemas/openapi.json. Run: python -m scripts.api_docs"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {
    "account": "Accounts",
    "orgs": "Organizations, keys, usage and billing",
    "plans": "Organizations, keys, usage and billing",
    "jobs": "Missions (shared by Coverage, Contract, Economics)",
    "events": "Missions (shared by Coverage, Contract, Economics)",
    "coverage": "Agent Coverage",
    "contracts": "Agent Contract",
    "economics": "Agent Economics",
    "failures": "FailureBank",
    "datasets": "Dataset Passport",
    "transfers": "Agent Transfer",
    "experiments": "Experiment Vault",
    "knowledge": "Knowledge Expiration",
    "capabilities": "API key grants",
    "verify": "Verify",
    "audit": "Audit",
    "sync": "Sync",
    "independence": "Independence",
    "topology": "Topology (experimental)",
    "health": "Operations",
}


def render():
    spec = json.loads((ROOT / "schemas/openapi.json").read_text(encoding="utf-8"))
    sections: dict[str, list[str]] = {}
    for path, methods in spec["paths"].items():
        group = GROUPS.get(path.split("/")[2], "Other")
        for method, op in methods.items():
            summary = (op.get("summary") or "").replace("|", "\\|")
            sections.setdefault(group, []).append(f"| `{method.upper()}` | `{path}` | {summary} |")
    out = [
        "# API reference",
        "",
        "Generated from `schemas/openapi.json` by `python -m scripts.api_docs`; do not edit by hand.",
        "Authentication: `X-API-Key` for product routes, `Authorization: Bearer <session>` for account",
        "and organization routes. Request and response schemas: `schemas/openapi.json`.",
        "",
    ]
    for group in dict.fromkeys(GROUPS.values()):
        if group in sections:
            out += [f"## {group}", "", "| Method | Path | Summary |", "|---|---|---|"]
            out += sections.pop(group) + [""]
    for group, rows in sections.items():
        out += [f"## {group}", "", "| Method | Path | Summary |", "|---|---|---|", *rows, ""]
    return "\n".join(out)


if __name__ == "__main__":
    (ROOT / "docs/api-reference.md").write_text(render(), encoding="utf-8", newline="\n")
