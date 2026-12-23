"""On-demand refresh of the shared Graphify map. Reserve graphify-out in Sync first."""

import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "graphify-out"
CLI = ROOT / ".local/t76/env/Scripts/graphify.exe"


def validate(graph):
    if not graph["nodes"] or not graph["links"]:
        raise ValueError("empty graph")
    for node in graph["nodes"]:
        source = node.get("source_file", "").replace(chr(92), "/").casefold()
        if (
            source.startswith(
                ("apps/", ".local/", ".git/", "node_modules/", "dist/", "../", "/", "./")
            )
            or ":" in source
            or ".." in source.split("/")
        ):
            raise ValueError("unexpected source outside the shared scope")
    return len(graph["nodes"]), len(graph["links"])


def refresh():
    excludes = set((ROOT / ".graphifyignore").read_text(encoding="utf-8-sig").splitlines())
    if (
        not {"apps/", "*.zip"} <= excludes
        or ".local/" not in (ROOT / ".gitignore").read_text().splitlines()
    ):
        raise ValueError("restore exclusions before refresh")
    if OUT.resolve() != OUT:
        raise ValueError("linked graph output")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "USERPROFILE",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "WINDIR",
            "LOCALAPPDATA",
            "APPDATA",
            "PATHEXT",
            "COMSPEC",
        }
    }
    env["PYTHONUTF8"] = "1"
    for args in (["extract", ".", "--code-only"], ["cluster-only", ".", "--no-viz"]):
        subprocess.run([CLI, *args], cwd=ROOT, env=env, check=True)
    return status()


def status():
    return validate(json.loads((OUT / "graph.json").read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["refresh", "status"])
    print(refresh() if parser.parse_args().action == "refresh" else status())
