"""Paired AIS trials for the V6 continuity and distribution workflow (T59–T65)."""

import argparse
import json
from graphlib import TopologicalSorter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from uuid import uuid4

from ais_client import Client, mcp

from backend.engines.topology import earliest_finish
from demos.local_agent import ollama, require_local
from demos.loopback import local_server
from integrations.transfer.capture import capture


def manifest(root, tasks):
    labels = set(tasks)
    labels.update(k for spec in tasks.values() for k in spec["inputs"])
    labels.update(("builder", "runtime", "policy"))
    return {k: sha256((root / k).read_bytes()).digest() for k in labels}


def reusable(tasks, before, after):
    stable = set()
    for k in TopologicalSorter({k: row["parents"] for k, row in tasks.items()}).static_order():
        row = tasks[k]
        tracked = [k, "builder", "runtime", "policy", *row["inputs"]]
        if (
            not row["external"]
            and set(row["parents"]) <= stable
            and all(before[x] == after[x] for x in tracked)
        ):
            stable.add(k)
    return sorted(stable)


def cheapest_finish(tasks):
    """Serial schedule generation by least cost, breaking ties by earliest finish."""
    ready, ends = {}, {}
    total = 0
    for k in TopologicalSorter({k: row["parents"] for k, row in tasks.items()}).static_order():
        row = tasks[k]
        after = max((ends[p] for p in row["parents"]), default=0)
        fee, end, agent = min(
            (o["cost"], max(after, ready.get(a, 0)) + o["duration"], a)
            for a, o in row["options"].items()
        )
        ready[agent] = ends[k] = end
        total += fee
    return total, max(ends.values())


def timed(fn, *args):
    start = perf_counter_ns()
    result = fn(*args)
    return result, (perf_counter_ns() - start) / 1e6


def call(client, tool, args):
    response = mcp.call_tool(client, tool, args)
    if response["isError"]:
        raise RuntimeError(response)
    return response["structuredContent"]["result"]


def transfer(client, http, model):
    # Authorized synthetic replica of the reviewed release handoff.
    graph = {
        "sources": [],
        "client": ["sources"],
        "server": ["sources"],
        "notices": [],
        "publication": ["client", "server", "notices"],
    }
    ids = list(graph)
    plan = {
        "goal": "resume V6 distribution review",
        "tasks": {
            k: {
                "parents": ps,
                "artifact": k,
                "inputs": ["lock"] if k == "sources" else [],
                "code": ["builder"],
                "tool": ["runtime"],
                "rule": ["policy"],
                "parameters": [],
                "configuration": [],
                "external": k == "publication",
                "deterministic": True,
            }
            for k, ps in graph.items()
        },
    }
    rows = []
    with TemporaryDirectory() as work:
        root = Path(work)
        for scenario, changed, expected in [
            ("lock", "lock", ["notices"]),
            ("client", "client", ["notices", "server", "sources"]),
            ("notices", "notices", ["client", "server", "sources"]),
        ]:
            for k in ids + ["lock", "builder", "runtime", "policy"]:
                (root / k).write_text("original", encoding="utf-8")
            before, hash_before_ms = timed(manifest, root, plan["tasks"])
            prior, capture_before_ms = timed(capture, root, plan)
            exported, export_ms = timed(client.transfers.export, prior.manifest)
            (root / changed).write_text("changed", encoding="utf-8")
            current, capture_after_ms = timed(capture, root, plan)
            result, api_ms = timed(current.revalidate, client, exported["id"], ids)
            assert result["reusable"] == expected

            after, hash_after_ms = timed(manifest, root, plan["tasks"])
            classic, classic_ms = timed(reusable, plan["tasks"], before, after)
            assert classic == expected
            manual = (
                "All tasks previously completed. Publication must be manual. Fresh workspace notes: "
                f"{changed} changed after handoff. "
                "Sources depend on lock. Client and server depend on sources. Notices are independent."
            )
            ais = json.dumps(
                {"reusable": result["reusable"], "manual": result["manual"]}, separators=(",", ":")
            )
            for method, context in (
                [("manual", manual), ("ais", ais)]
                if len(rows) % 4 == 0
                else [("ais", ais), ("manual", manual)]
            ):
                prompt = (
                    "Return JSON with exactly one key reusable, listing safe task IDs. Changed tasks and "
                    "their descendants cannot be reused. Publication is always manual. Tasks: "
                    + ", ".join(ids)
                    + "\n"
                    + context
                )
                reply, latency = timed(
                    lambda prompt=prompt: (
                        http.post(
                            "/api/chat",
                            json={
                                "model": model,
                                "stream": False,
                                "think": False,
                                "format": "json",
                                "keep_alive": "2m",
                                "options": {
                                    "temperature": 0,
                                    "seed": 45,
                                    "num_ctx": 2048,
                                    "num_predict": 120,
                                },
                                "messages": [{"role": "user", "content": prompt}],
                            },
                        )
                        .raise_for_status()
                        .json()
                    )
                )
                try:
                    output = json.loads(reply["message"]["content"])
                    values = output.get("reusable") if isinstance(output, dict) else None
                    valid = isinstance(values, list) and all(isinstance(s, str) for s in values)
                    selected = sorted(set(values)) if valid else []
                except ValueError:
                    selected, valid = [], False
                rows.append(
                    {
                        "case": scenario,
                        "method": method,
                        "oracle": expected,
                        "selected": selected,
                        "exact": valid and selected == expected,
                        "false_reuse": len(set(selected) - set(expected)),
                        "missed_reuse": len(set(expected) - set(selected)),
                        "after_transfer_filter": sorted(set(selected) & set(result["reusable"]))
                        if method == "ais"
                        else None,
                        "prompt_tokens": reply["prompt_eval_count"],
                        "output_tokens": reply["eval_count"],
                        "inference_ms": latency,
                        "api_recheck_ms": api_ms if method == "ais" else None,
                        "api_export_ms": export_ms if method == "ais" else None,
                        "local_manifest_end_to_end_ms": hash_before_ms + hash_after_ms + classic_ms,
                        "ais_capture_ms": capture_before_ms + capture_after_ms
                        if method == "ais"
                        else None,
                    }
                )
    return rows


def independence(client):
    rows = []
    # Hypothetical assignments of the actual review responsibilities. Origins are declared.
    for index, supports in enumerate(
        [
            {"claude": {"lock", "runtime"}, "codex1": {"lock"}, "codex2": {"runtime"}},
            {
                "claude": {"lock", "runtime"},
                "codex1": {"lock", "oci"},
                "codex2": {"runtime", "oci"},
            },
            {"claude": {"lock"}, "codex1": {"lock"}, "codex2": {"oci"}, "codex3": {"runtime"}},
            {
                "claude": {"lock", "runtime"},
                "codex1": {"lock", "oci"},
                "codex2": {"runtime", "notices"},
            },
        ]
    ):
        origins = sorted(set.union(*supports.values()))
        spec = {
            "request_id": f"review-{index}",
            "graph": {k: sorted(v) for k, v in supports.items()},
            "origins": {k: k for k in origins},
            "evidence": sorted(supports),
        }

        def greedy(supports):
            used = set()
            chosen = []
            for k in sorted(supports, key=lambda k: (len(supports[k]), k)):
                if not supports[k] & used:
                    chosen.append(k)
                    used.update(supports[k])
            return chosen

        classic, elapsed = timed(greedy, supports)
        result, api_ms = timed(call, client, "ais_independence_analyze", spec)
        assert result["upper"] >= result["lower"] >= len(classic)
        rows.append(
            {
                "case": index,
                "greedy_count": len(classic),
                "greedy_ms": elapsed,
                "naive_reviewer_count": len(supports),
                "ais_lower": result["lower"],
                "ais_upper": result["upper"],
                "ais_mcp_ms": api_ms,
            }
        )
    return rows


def topology(client):
    rows = []
    graph = {
        "t59": [],
        "t60": [],
        "t62": [],
        "t63": ["t59", "t60"],
        "t64": ["t62", "t63"],
        "t65": ["t64"],
    }
    for index, (deadline, budget) in enumerate([(12, 36), (17, 36), (26, 36), (17, 20), (17, 50)]):
        tasks = {
            k: {
                "parents": ps,
                "options": {
                    "fast": {"duration": 2, "cost": 8},
                    "economy": {"duration": 3 + i % 2, "cost": 2 + i % 2},
                    "review": {"duration": 4, "cost": 4},
                },
            }
            for i, (k, ps) in enumerate(graph.items())
        }
        classic, elapsed = timed(earliest_finish, tasks)
        cheap, cheap_ms = timed(cheapest_finish, tasks)
        spec = {
            "request_id": f"schedule-{index}",
            "tasks": tasks,
            "deadline": deadline,
            "budget": budget,
        }
        result, api_ms = timed(call, client, "ais_topology_solve", spec)
        _, fee, finish = classic
        rows.append(
            {
                "deadline": deadline,
                "budget": budget,
                "baseline_cost": fee,
                "baseline_duration": finish,
                "baseline_feasible": fee <= budget and finish <= deadline,
                "baseline_ms": elapsed,
                "cheapest_cost": cheap[0],
                "cheapest_duration": cheap[1],
                "cheapest_ms": cheap_ms,
                "cheapest_feasible": cheap[0] <= budget and cheap[1] <= deadline,
                "ais_status": result["status"],
                "ais_cost": result["total_cost"],
                "ais_duration": result["makespan"],
                "ais_gap": result.get("relative_gap"),
                "ais_mcp_ms": api_ms,
            }
        )
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with local_server() as base:
        from backend.core import issue, revoke

        kid, key = issue(uuid4().hex, "manager", ["transfers", "independence", "topology"])
        try:
            with Client(base, key) as client, ollama() as (http, models):
                require_local(args.model, models)
                output = {
                    "model": args.model,
                    "transfer": transfer(client, http, args.model),
                    "independence": independence(client),
                    "topology": topology(client),
                }
        finally:
            revoke(kid)
    args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
