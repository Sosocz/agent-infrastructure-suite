"""Refresh the shared evidence matrix from the current SDK, contract and graph."""

import json
import re
import tomllib
from collections import Counter
from pathlib import Path

from ais_client.mcp import describe_grants

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads((ROOT / path).read_bytes())


def generate():
    contract = read("schemas/openapi.json")
    data = read("research/program/concepts-t75.json")
    history = read("research/integration/astra-c1/inventory.json")
    if len(history) != 31 or [x["id"] for x in data["concepts"]] != [
        f"{i:02}" for i in range(1, 23)
    ] + ["pulse"]:
        raise ValueError("unexpected evidence baseline")
    graph = read("graphify-out/graph.json")
    files = Counter(n.get("source_file", "").replace(chr(92), "/") for n in graph["nodes"])

    def module(key):
        return {
            "routes": [
                method.upper() + " " + p
                for p, methods in contract["paths"].items()
                if p.startswith("/v1/" + key + "/") or p == "/v1/" + key
                for method in methods
                if method in {"get", "post", "put", "delete", "patch"}
            ],
            "mcp": {
                r: sorted(t["name"] for t in describe_grants({"modules": [key], "role": r}))
                for r in ["manager", "reader", "agent", "observer", "reviewer"]
            },
        }

    for row in data["concepts"]:
        if row["id"] == "04":
            row.update(
                artefact="backend/engines/preview.py",
                test="tests/test_preview_engine.py",
                missing="External provider dry-run parity and field evaluation.",
                comparison="T76 SQLite local oracle, failure before a write, stale final target, no external action.",
            )
        row["graph_nodes"] = {p: files[p] for p in re.findall(r"[\w/.-]+\.py\b", row["artefact"])}
    capabilities = []
    for row in history:
        capabilities.append(
            {
                "id": row["id"],
                "name": row["capability"],
                "historical_status_t73": row["state"],
                "graph_nodes": {p: files[p] for p in row["source_hashes"]},
                "evidence_t73": row["existing_validation"],
                "limits_t73": row["limitation"],
            }
        )
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    progress = read("research/program/evidence-t78.json")
    current = read("research/program/evidence-t79.json")
    for group in ("concepts", "capabilities"):
        progress[group].update(current[group])
    for key in ("phase", "resume"):
        progress[key] = current[key]
    for capability in capabilities:
        entry = progress["capabilities"].get(str(capability["id"]))
        if entry:
            assert entry["route"] in contract["paths"]
            capability["current_evidence"] = entry
    for row in data["concepts"]:
        evidence = progress["concepts"].get(row["id"])
        if evidence:
            row["historical_status_t75"] = row["status"]
            row["historical_missing"] = row.get("missing")
            row["status"] = evidence["status"]
            for interface in evidence["interfaces"]:
                if " /v1/" in interface:
                    verb, path = interface.split()
                    if verb.lower() not in contract["paths"].get(path, {}):
                        raise ValueError(f"unavailable route {interface}")
            for path in evidence.get("tests", []) + evidence.get("evidence", []):
                if not (ROOT / path).is_file():
                    raise ValueError(f"missing evidence {path}")
            row["current_evidence"] = evidence
            row["scope"] = evidence["scope"]
            row["historical_artefact"] = row.pop("artefact", None)
            row["historical_test"] = row.pop("test", None)
            row["historical_graph_nodes"] = row.pop("graph_nodes")
            for key in ("reason", "counterexample", "comparison"):
                if key in row:
                    row["historical_" + key] = row.pop(key)
            row["missing"] = "; ".join(evidence.get("limits", []))
    return {
        "scope": "T76 shared matrix with T78 baseline and T79 consolidation evidence. Graph counts indicate indexed symbols. T73 and T75 statuses are historical. See each capability scope and limits.",
        "phase": progress["phase"],
        "resume": progress["resume"],
        "products": {
            k: module(k)
            for k in ("verify", "audit", "transfers", "sync", "independence", "topology")
        },
        "legacy": {
            k: module(k)
            for k in (
                "coverage",
                "contracts",
                "economics",
                "failures",
                "datasets",
                "transfers",
                "experiments",
                "knowledge",
            )
        },
        "capabilities": capabilities,
        "concepts": data["concepts"][:-1],
        "pulse": data["concepts"][-1],
        "definitions": data["statuses"],
        "python_lock": [
            {
                "name": p["name"],
                "version": p.get("version"),
                "dependencies": sorted({d["name"] for d in p.get("dependencies", [])}),
            }
            for p in lock["package"]
        ],
    }


if __name__ == "__main__":
    output = ROOT / "research/program/matrix-t76.json"
    output.write_text(
        json.dumps(generate(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
