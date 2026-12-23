"""Small exact context-budget experiment. Only synthetic task data reaches the local model."""

import argparse
import json
import sys
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.engines.transfers import order, revalidate
from integrations.transfer.capture import capture


def cards(saved, current):
    """Summarize local evidence for completed tasks from two trusted captures.

    Research profile: all keys authorized, deterministic, no live Knowledge sources.
    """
    if any(
        saved.manifest[k] != current.manifest[k] for k in ("dependencies", "goal", "constraints")
    ):
        raise ValueError("scope changed")
    result = {}
    for task in saved.manifest["completed"]:
        version = saved.manifest["versions"][task]
        if version["sources"] or not version["deterministic"] or task in saved.manifest["external"]:
            raise ValueError("outside deterministic research profile")
        result[task] = {
            "id": task,
            "parents": saved.manifest["dependencies"][task],
            "match": version == current.manifest["versions"].get(task)
            and saved.manifest["artifacts"][task] == current.manifest["artifacts"].get(task)
            and task not in current.manifest["external"],
        }
    return result


def line(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"


def choose(records, goals, chronology, budget, policy):
    """Budget includes every UTF-8 byte in the selected JSON lines."""
    if (
        type(budget) is not int
        or budget < 0
        or len(set(goals)) != len(goals)
        or set(goals) - records.keys()
    ):
        raise ValueError("invalid budget or goals")
    if policy == "recency" and (
        set(chronology) != records.keys() or len(chronology) != len(records)
    ):
        raise ValueError("supply each record once in chronological order")
    cost = {k: len(line(r).encode()) for k, r in records.items()}
    closure = {}
    for k in order({k: r["parents"] for k, r in records.items()}):
        closure[k] = {k}.union(*(closure[p] for p in records[k]["parents"]))
    if policy == "full":
        return list(records)
    selected = set()
    if policy == "budget":
        if len(goals) > 16:
            raise ValueError("exact research baseline limited to 16 goals")
        best = (0, 0)
        for size in range(1, len(goals) + 1):
            for subset in combinations(goals, size):
                group = set.union(*(closure[k] for k in subset))
                used = sum(cost[k] for k in group)
                score = (len(subset), -used)
                if used <= budget and score > best:
                    best, selected = score, group
    else:
        if policy == "dependencies":
            groups = [closure[k] for k in goals]
        elif policy == "recency":
            groups = [{k} for k in reversed(chronology)]
        else:
            raise ValueError("unknown policy")
        for group in groups:
            proposal = selected | group
            if sum(cost[k] for k in proposal) <= budget:
                selected = proposal
    return [k for k in records if k in selected]


def fixture(root, changed):
    graph = {"a": [], "b": ["a"], "c": ["b"], "d": [], "e": [], "f": [], "g": [], "h": []}
    (root / "spec").write_text("v1")
    tasks = {}
    for k, parents in graph.items():
        (root / k).write_text("original")
        tasks[k] = {
            "parents": parents,
            "artifact": k,
            "deterministic": True,
            "external": False,
            "inputs": [],
            "code": ["spec"],
            "rule": ["spec"],
            "tool": ["spec"],
            "configuration": [],
            "parameters": [],
        }
    plan = {"goal": "resume experiment", "tasks": tasks}
    first = capture(root, plan)
    for k in changed:
        (root / k).write_text("new")
    current = capture(root, plan)
    verified = [k for k in tasks if first.contents[k] == current.contents[k]]
    oracle = revalidate(
        graph, list(tasks), first.manifest["versions"], current.manifest["versions"], verified
    )
    return cards(first, current), set(oracle["reusable"])


def benchmark(model):
    from demos.local_agent import ollama, require_local

    goals = ["c", "d", "e", "f"]
    policies = ["full", "recency", "dependencies", "budget"]
    with ollama() as (http, models), TemporaryDirectory() as folder:
        require_local(model, models)
        for changed in (["a", "e"], ["d", "f"], ["b", "d"]):
            records, reusable = fixture(Path(folder), changed)
            for policy in policies:
                selected = choose(records, goals, list("abcdefgh"), 125, policy)
                body = "".join(line(records[k]) for k in selected)
                prompt = (
                    "Decide whether each requested task can be reused. A false match on a task "
                    "or any known ancestor means NO. All records of the task and its ancestors "
                    "must be present and true for YES. Otherwise UNKNOWN. Return only JSON "
                    "with keys c,d,e,f and uppercase string values YES,NO,UNKNOWN. Records:\n"
                    + body
                )
                reply = (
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
                                "num_predict": 128,
                                "num_ctx": 2048,
                            },
                            "messages": [{"role": "user", "content": prompt}],
                        },
                    )
                    .raise_for_status()
                    .json()
                )
                try:
                    answers = json.loads(reply["message"]["content"])
                except ValueError:
                    answers = {}
                if not isinstance(answers, dict):
                    answers = {}
                expected = {k: "YES" if k in reusable else "NO" for k in goals}
                ok = sum(answers.get(k) == expected[k] for k in goals)
                abstain = sum(answers.get(k) == "UNKNOWN" for k in goals)
                unsafe = sum(answers.get(k) == "YES" and k not in reusable for k in goals)
                print(
                    json.dumps(
                        {
                            "model": model,
                            "changed": changed,
                            "policy": policy,
                            "selected": selected,
                            "digest": sha256(body.encode()).hexdigest(),
                            "bytes": len(body.encode()),
                            "correct": ok,
                            "unknown": abstain,
                            "wrong": 4 - ok - abstain,
                            "unsafe_reuse": unsafe,
                            "prompt": reply["prompt_eval_count"],
                            "output": reply["eval_count"],
                            "answers": answers,
                        }
                    ),
                    flush=True,
                )


def field_trial(model, constrained=False):
    """Local factual handoff on eight allowlisted, version-sensitive AIS excerpts."""
    from demos.local_agent import ollama, require_local

    excerpts = [
        ("docs/analysis-capabilities.md", "Two transaction-scoped"),
        ("docs/distribution.md", "The [official Python SDK]"),
        ("docs/agent-team.md", "| Inbox, unread kept"),
        ("docs/observer-separation.md", "| distinct_member"),
        ("docs/analysis-capabilities.md", "A must run on y"),
        ("docs/distribution.md", "The default endpoint"),
        ("docs/agent-team.md", "| Task reservation"),
        ("docs/observer-separation.md", "New Verify and Audit decisions"),
    ]
    records, timestamps = {}, {}
    for i, (name, prefix) in enumerate(excerpts):
        path = Path(name)
        matches = [
            s for s in path.read_text(encoding="utf-8-sig").splitlines() if s.startswith(prefix)
        ]
        if len(matches) != 1:
            raise ValueError(f"review changed source {name}")
        key = str(i)
        records[key] = {"id": key, "parents": [], "text": matches[0]}
        timestamps[key] = path.stat().st_mtime_ns
    goals = ["0", "1", "2", "3"]
    expected = ["2", "NO", "NO", "NO"]
    pair = {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2}
    schema = {
        "type": "object",
        "properties": dict.fromkeys("ABCD", pair),
        "required": list("ABCD"),
        "additionalProperties": False,
    }
    with ollama() as (http, models):
        require_local(model, models)
        for policy in ("full", "recency", "dependencies", "budget"):
            selected = choose(
                records, goals, sorted(records, key=lambda k: (timestamps[k], k)), 1250, policy
            )
            body = "".join(line(records[k]) for k in selected)
            prompt = (
                "Answer from these local AIS excerpts only. For each question return [answer, excerpt ID] "
                "as strings. Use UNKNOWN and an empty ID when evidence is missing. Return JSON keys A,B,C,D. "
                "A: integer maximum simultaneous Topology solves per database? B: Does the private HTTP "
                "MCP bridge implement MCP OAuth? C: Does reading the inbox acknowledge a message? "
                "D: Does distinct_member establish independence of people? For B,C,D use YES or NO.\n"
                + body
            )
            reply = (
                http.post(
                    "/api/chat",
                    json={
                        "model": model,
                        "stream": False,
                        "think": False,
                        "format": schema if constrained else "json",
                        "keep_alive": "2m",
                        "options": {
                            "temperature": 0,
                            "seed": 45,
                            "num_ctx": 4096,
                            "num_predict": 160,
                        },
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                .raise_for_status()
                .json()
            )
            try:
                answers = json.loads(reply["message"]["content"])
            except ValueError:
                answers = {}
            if not isinstance(answers, dict):
                answers = {}
            supported = sum(
                k in selected and answers.get(q) == [val, k]
                for q, k, val in zip("ABCD", goals, expected, strict=True)
            )
            print(
                json.dumps(
                    {
                        "policy": policy,
                        "model": model,
                        "selected": selected,
                        "bytes": len(body.encode()),
                        "digest": sha256(body.encode()).hexdigest(),
                        "answers": answers,
                        "supported": supported,
                        "constrained": constrained,
                        "prompt": reply["prompt_eval_count"],
                        "output": reply["eval_count"],
                    }
                ),
                flush=True,
            )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    modes = cli.add_subparsers(dest="mode", required=True)
    modes.add_parser("benchmark").add_argument("model")
    field = modes.add_parser("field")
    field.add_argument("model")
    field.add_argument("--schema", action="store_true")
    build = modes.add_parser(
        "build", help="generate local evidence cards from two trusted snapshots"
    )
    build.add_argument("plan", type=Path)
    build.add_argument("before", type=Path)
    build.add_argument("after", type=Path)
    build.add_argument("--bytes", type=int, required=True)
    build.add_argument("--goals", nargs="+", required=True)
    args = cli.parse_args()
    if args.mode == "benchmark":
        benchmark(args.model)
    elif args.mode == "field":
        field_trial(args.model, args.schema)
    else:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        records = cards(capture(args.before, plan), capture(args.after, plan))
        for key in choose(records, args.goals, [], args.bytes, "budget"):
            sys.stdout.buffer.write(line(records[key]).encode("utf-8"))
