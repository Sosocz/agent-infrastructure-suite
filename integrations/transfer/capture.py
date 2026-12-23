"""Capture explicit file inputs and optional Git index identities. No model or shell history."""

import argparse
import json
import re
import subprocess
from dataclasses import dataclass
from graphlib import TopologicalSorter
from hashlib import sha256
from pathlib import Path

from integrations.verify.files import DEVICE, _read

FIELDS = ("inputs", "code", "rule", "tool", "parameters", "configuration")
MAX_BYTES = 64 * 1024**2


def fingerprint(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read_file(root, label, limit):
    path = root
    for part in label.split("/"):
        if (
            not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", part)
            or part.endswith(".")
            or DEVICE.fullmatch(part.split(".")[0].lower())
            or part.lower().endswith((".key", ".pem", ".pfx", ".env", ".sqlite", ".db"))
        ):
            raise ValueError("unsafe capture path")
        path = path / part
        if path.is_symlink() or path.is_junction():
            raise ValueError("linked capture path")
    if not path.resolve(strict=True).is_relative_to(root):
        raise ValueError("outside authorized root")
    return _read(path, min(16 * 1024**2, limit))


def git_version(root, label):
    """Read the exact tracked index entry. Do not fetch, stage or read other paths."""
    raw = subprocess.run(
        [
            "git",
            "--no-optional-locks",
            "--literal-pathspecs",
            "-c",
            "core.fsmonitor=false",
            "ls-files",
            "--stage",
            "-z",
            "--",
            label,
        ],
        cwd=root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=10,
        check=True,
    ).stdout
    if not re.fullmatch(
        rb"100(?:644|755) [a-f0-9]{40}(?:[a-f0-9]{24})? 0\t" + re.escape(label.encode()) + b"\x00",
        raw,
    ):
        raise ValueError("expected one tracked regular file")
    return sha256(raw).hexdigest()


@dataclass
class Capture:
    manifest: dict
    contents: dict[str, bytes]

    def revalidate(self, client, transfer, authorized):
        prior = client.transfers.get(transfer)["manifest"]
        if any(
            self.manifest[key] != prior.get(key, [])
            for key in ("goal", "constraints", "dependencies")
        ):
            raise ValueError("task scope changed, export a new manifest")
        if not set(authorized) <= prior["dependencies"].keys():
            raise ValueError("unknown authorization")
        new_results = self.manifest["versions"].keys() - prior["completed"]
        allowed = (
            set(authorized) - set(self.manifest["external"]) - set(prior.get("external") or [])
        ) & set(prior["completed"])
        return client.transfers.revalidate(
            transfer,
            current={k: v for k, v in self.manifest["versions"].items() if k not in new_results},
            authorized=sorted(allowed),
            external=self.manifest["external"],
            contents={k: v for k, v in self.contents.items() if k in allowed},
        )


def capture(root, plan, *, git=False):
    """Run on an immutable authorized snapshot with a trusted, external task plan."""
    if root.is_symlink() or root.is_junction() or not root.is_dir():
        raise ValueError("snapshot required")
    root = root.resolve(strict=True)
    tasks = plan["tasks"]
    if not 1 <= len(tasks) <= 10000:
        raise ValueError("invalid task count")
    cache = {}
    remaining = MAX_BYTES

    def read(label):
        nonlocal remaining
        if label not in cache:
            raw = read_file(root, label, remaining)
            remaining -= len(raw)
            cache[label] = raw
        return cache[label]

    graph = {}
    for key, task in tasks.items():
        parents = task.get("parents")
        if not isinstance(parents, list) or not all(isinstance(p, str) for p in parents):
            raise ValueError(f"invalid parents for {key}")
        if len(set(parents)) != len(parents):
            raise ValueError(f"duplicate parent for {key}")
        for parent in parents:
            if parent not in tasks:
                raise ValueError(f"missing parent {parent} for {key}")
            if "artifact" in task and "artifact" not in tasks[parent]:
                raise ValueError(f"incomplete parent {parent} for completed task {key}")
        graph[key] = parents
    TopologicalSorter(graph).prepare()
    contents = {k: read(t["artifact"]) for k, t in tasks.items() if "artifact" in t}
    hashes = {k: sha256(raw).hexdigest() for k, raw in contents.items()}
    external, versions = [], {}
    for key, task in tasks.items():
        # A missing effect classification is never permission to replay.
        if task.get("external") is not False:
            external.append(key)
        if key not in contents:
            continue
        version = {}
        for field in FIELDS:
            paths = task[field]
            if type(paths) is not list or (not paths and field in ("rule", "code", "tool")):
                raise ValueError("declare version inputs")
            version[field] = fingerprint(
                [
                    (p, sha256(read(p)).hexdigest(), git_version(root, p) if git else None)
                    for p in paths
                ]
            )
        versions[key] = dict(
            version,
            deterministic=task.get("deterministic") is True,
            parents={p: hashes[p] for p in graph[key]},
            sources=task.get("sources", {}),
        )
    return Capture(
        {
            "goal": plan["goal"],
            "dependencies": graph,
            "completed": sorted(contents),
            "artifacts": hashes,
            "external": sorted(external),
            "versions": versions,
            "constraints": plan.get("constraints", []),
        },
        contents,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--git", action="store_true")
    args = parser.parse_args()
    plan = json.loads(_read(args.plan, 1024**2))
    try:
        snapshot = capture(args.snapshot, plan, git=args.git)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(snapshot.manifest, sort_keys=True))


if __name__ == "__main__":
    main()
