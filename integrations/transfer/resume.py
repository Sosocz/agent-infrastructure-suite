"""Closed local text-index runner and Transfer consumer.

Only the operator issues the trace pin and the per-consumer grant. Use a
read-only snapshot for resume. Arbitrary programs cannot claim this profile.
"""

import json
import re
from copy import deepcopy
from graphlib import TopologicalSorter
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType

from integrations.transfer.capture import (
    FIELDS,
    MAX_BYTES,
    capture,
    fingerprint,
    git_version,
    read_file,
)
from integrations.transfer.evidence import policy_digest, prepare
from integrations.verify.files import DEVICE

PROFILE = "ais.text-index.v1"


def _root(path):
    path = Path(path).absolute()
    if not path.is_dir() or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
        raise ValueError("plain snapshot required")
    return path.resolve(strict=True)


def _output(key):
    if not re.fullmatch("[a-zA-Z0-9_-]{1,96}", key) or DEVICE.fullmatch(key.lower()):
        raise ValueError("invalid index name")
    return key + ".index.json"


def run_index(root, recipes, *, git=False):
    """Build word counts and trace actual reads. Recipes come from the runner,
    separately from the transfer manifest. Work in a fresh private directory.
    """
    root = _root(root)
    if not 1 <= len(recipes) <= 512 or len({k.lower() for k in recipes}) != len(recipes):
        raise ValueError("invalid recipes")
    graph = {k: v["parents"] for k, v in recipes.items()}
    trace, remaining = {}, MAX_BYTES
    for key in TopologicalSorter(graph).static_order():
        task = recipes[key]
        name = _output(key)
        if (
            task["artifact"] != name
            or task.get("external") is not False
            or task.get("deterministic") is not True
        ):
            raise ValueError("unsupported operation")
        versions = {}
        counts = {}
        for field in FIELDS:
            seen = []
            for label in task[field]:
                if not label.lower().endswith(
                    (".txt", ".md", ".py", ".csv", ".json")
                ) or label.lower().endswith(".index.json"):
                    raise ValueError("plain text sources only")
                raw = read_file(root, label, remaining)
                remaining -= len(raw)
                if b"\x00" in raw or raw.startswith(b"PK\x03\x04"):
                    raise ValueError("invalid text input")
                text = raw.decode("utf-8")
                if field == "inputs":
                    counts[label] = len(text.split())
                seen.append(
                    (label, sha256(raw).hexdigest(), git_version(root, label) if git else None)
                )
            versions[field] = fingerprint(seen)
        parents = {}
        for parent in graph[key]:
            data = read_file(root, _output(parent), remaining)
            remaining -= len(data)
            parents[parent] = sha256(data).hexdigest()
            if parents[parent] != trace[parent]["artifact"]:
                raise ValueError("parent changed")
            counts.update(json.loads(data))
        payload = json.dumps(counts, sort_keys=True, separators=(",", ":")).encode()
        with (root / name).open("xb") as stream:
            stream.write(payload)
        trace[key] = {
            "profile": PROFILE,
            "complete": True,
            "recipe": fingerprint(task),
            "artifact": sha256(payload).hexdigest(),
            "version": dict(
                versions, parents=parents, deterministic=True, sources=task.get("sources", {})
            ),
        }
    return trace


def resume(client, root, plan, trace, authority, goals, mandatory, budget, execute, *, git=False):
    """Deliver only consumed bytes. authority() is an independent current,
    consumer-specific grant. Exclude ambiguous tasks from its allowed set.
    No action is retried and no file path is handed to the executor.
    """
    plan, trace, goals, mandatory = deepcopy((plan, trace, goals, mandatory))
    grant = deepcopy(authority())
    policy = policy_digest(goals, mandatory)
    if grant.get("trace") != fingerprint(trace) or grant.get("policy") != policy:
        raise ValueError("unattested provenance or changed policy")
    tasks = plan["tasks"]
    if not 1 <= len(tasks) <= 512:
        raise ValueError("invalid task count")
    graph = {key: task["parents"] for key, task in tasks.items()}
    candidates = set()
    for key in TopologicalSorter(graph).static_order():
        task = tasks[key]
        row = trace.get(key) or {}
        version = row.get("version") or {}
        if (
            key in grant["allowed"]
            and row.get("complete") is True
            and row.get("profile") == PROFILE
            and row.get("recipe") == fingerprint(task)
            and task.get("artifact") == _output(key)
            and task.get("external") is False
            and task.get("deterministic") is True
            and set(graph[key]) == set(version.get("parents", {})) <= candidates
        ):
            candidates.add(key)
        else:
            task.pop("artifact", None)
    current = capture(_root(root), plan, git=git)
    observed = {
        key: list(trace[key]["version"]["parents"])
        for key in candidates
        if current.manifest["versions"][key] == trace[key]["version"]
        and current.manifest["artifacts"][key] == trace[key]["artifact"]
    }
    packet = prepare(
        client, grant["transfer"], grant["revision"], current, observed, goals, mandatory, budget
    )
    if not packet.selection["covered"]:
        raise ValueError("no eligible evidence")

    def resolve():
        if authority() != grant:
            raise ValueError("grant changed")
        return observed

    data = packet.consume(client, current, resolve, current_policy_digest=policy)
    return execute(MappingProxyType(data))


def resume_index(*args, **kwargs):
    """Resume the interrupted aggregation of a corpus, using verified indexes only."""

    def aggregate(verified):
        counts = {}
        for payload in verified.values():
            for source, words in json.loads(payload).items():
                if counts.setdefault(source, words) != words:
                    raise ValueError("contradictory counts")
        return {"sources": len(counts), "words": sum(counts.values()), "indexes": sorted(verified)}

    return resume(*args, **kwargs, execute=aggregate)
