"""Prototype of an extension host. It never imports a brick, and a brick never imports AIS.

    python research/next/host.py list
    python research/next/host.py run effects < request.json

A brick is one folder: manifest.json and engine.py. The engine is a pure function, JSON in, JSON out, started in its
own interpreter with an empty environment. The host validates the envelope, applies the timeout and returns a receipt
that binds brick, code, input and output. Tenant checks, credits, signatures and storage stay in the AIS core, which
would call `run` exactly like a remote service.

A separate process is not a sandbox: a brick from a third party also needs an OS-level isolation (container, no
network). Only reviewed code may be placed in bricks/.
"""

import ast
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

BRICKS = Path(__file__).resolve().parent / "bricks"
FIELDS = {
    "id", "version", "title", "status", "contract", "input", "output", "guarantee",
    "dependencies", "timeout_seconds", "data_access", "can_execute",
}  # fmt: skip
MAX_BYTES = 1_000_000
# Runs the engine given as the first argument. Only the folders of its declared dependencies are added to the path.
START = "import sys; sys.path += sys.argv[2:]; exec(compile(sys.argv[1], 'engine.py', 'exec'))"


class Refused(ValueError):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(name, root=BRICKS):
    folder = root / name
    if not name.isidentifier() or not folder.is_dir():
        raise Refused("unknown_brick")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if set(manifest) != FIELDS or manifest["id"] != name or manifest["contract"] != 1:
        raise Refused("invalid_manifest")
    if manifest["can_execute"] or manifest["data_access"] != "none":
        raise Refused("only_pure_advisory_bricks")
    code = (folder / "engine.py").read_bytes()
    imported = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add("." if node.level else node.module.split(".")[0])
    if extra := imported - set(sys.stdlib_module_names) - set(manifest["dependencies"]):
        raise Refused(f"undeclared_import:{min(extra)}")
    return manifest, code


def folders(dependencies):
    found = [importlib.util.find_spec(name) for name in dependencies]
    if None in found:
        raise Refused("missing_dependency")
    return sorted({str(Path(spec.origin).parents[1]) for spec in found})


def run(name, payload, root=BRICKS):
    manifest, code = load(name, root)
    missing = set(manifest["input"]) - set(payload)
    if missing:
        raise Refused(f"missing_input:{min(missing)}")
    sent = canonical(payload)
    if len(sent) > MAX_BYTES:
        raise Refused("input_too_large")
    env = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}
    try:
        # The checked bytes are the executed bytes: the file is not read a second time.
        done = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                START,
                code.decode("utf-8"),
                *folders(manifest["dependencies"]),
            ],
            check=False,
            input=sent,
            capture_output=True,
            timeout=manifest["timeout_seconds"],
            env=env,
        )
    except subprocess.TimeoutExpired:
        raise Refused("timeout") from None
    if done.returncode or len(done.stdout) > MAX_BYTES:
        raise Refused("brick_failed")
    try:
        result = json.loads(done.stdout)
    except ValueError:
        raise Refused("brick_failed") from None
    if not isinstance(result, dict) or not set(manifest["output"]) | {"assumptions"} <= set(result):
        raise Refused("incomplete_output")
    receipt = {
        "brick": name,
        "version": manifest["version"],
        "status": manifest["status"],
        "guarantee": manifest["guarantee"],
        "code_sha256": sha(code),
        "input_sha256": sha(sent),
        "output_sha256": sha(canonical(result)),
    }
    return {"result": result, "receipt": receipt}


if __name__ == "__main__":
    if sys.argv[1:] == ["list"]:
        for path in sorted(BRICKS.iterdir()):
            m = load(path.name)[0]
            print(f"{m['id']:<14} {m['version']}  {m['status']}  {m['title']}  [{m['guarantee']}]")
    elif len(sys.argv) == 3 and sys.argv[1] == "run":
        print(json.dumps(run(sys.argv[2], json.load(sys.stdin)), indent=1, sort_keys=True))
    else:
        sys.exit(__doc__)
