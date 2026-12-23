"""Use the pinned official OSV Scanner release on lockfiles only."""

import hashlib
import platform
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "v2.8.0"
NAME = "osv-scanner_windows_amd64.exe"
SHA256 = "ab2fb619a98d3288f99d275e4076054abf70d0acdc79b27a88c083533d2aed47"
URL = f"https://github.com/google/osv-scanner/releases/download/{VERSION}/{NAME}"
LOCKFILES = (
    "uv.lock",
    "package-lock.json",
    "integrations/mcp_v2/uv.lock",
    "quality/uv.lock",
    "quality/inspector/package-lock.json",
)


def main():
    if platform.system() != "Windows" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise RuntimeError(
            "Use the matching verified upstream OSV Scanner binary for your platform"
        )
    output = ROOT / ".local/quality"
    output.mkdir(parents=True, exist_ok=True)
    binary = output / f"osv-scanner-{VERSION}.exe"
    if not binary.exists():
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read(100 * 1024 * 1024 + 1)
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise ValueError("OSV Scanner release digest mismatch")
        with binary.open("xb") as file:
            file.write(data)
    if hashlib.sha256(binary.read_bytes()).hexdigest() != SHA256:
        raise ValueError("OSV Scanner release digest mismatch")
    args = [str(binary), "scan", "source"]
    for path in LOCKFILES:
        args.extend(("--lockfile", path))
    args.extend(("--format", "json", "--output-file", str(output / "osv-current.json")))
    # Only public dependency identifiers are sent for advisory lookup.
    return subprocess.run(args, cwd=ROOT, timeout=180, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
