"""Internal source export only. See research/v2/README.md for scope and exclusions."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

MANIFEST = Path(__file__).with_name("source-files.json")
ROOT = MANIFEST.resolve().parents[1]
ROOT_FILES = {
    ".dockerignore",
    "Dockerfile",
    "Dockerfile.pilot-db",
    "Dockerfile.pilot-db.dockerignore",
    "alembic.ini",
    "docker-compose.yml",
    "pyproject.toml",
    "uv.lock",
    "package.json",
    "package-lock.json",
    "start_local.py",
}
# Single files outside the rules below: container recipe, local start, observers copied by the image.
EXTRA = {
    "apps/dashboard/Dockerfile",
    "apps/dashboard/app/icon.svg",
    "apps/dashboard/local/stack.py",
    "integrations/verify/cooperative.py",
    "integrations/verify/recovery.py",
    # The private pilot and its two guides. Its state folder holds secrets and is never listed.
    "docs/pilot.md",
    "docs/runbook.md",
    "infrastructure/pilot/Caddyfile",
    "infrastructure/pilot/backup/Dockerfile",
    "infrastructure/pilot/backup/backup.sh",
    "infrastructure/pilot/compose.yml",
    "infrastructure/pilot/monitoring/alerts.test.yml",
    "infrastructure/pilot/monitoring/alerts.yml",
    "infrastructure/pilot/monitoring/blackbox.yml",
    "infrastructure/pilot/monitoring/prometheus.yml",
    "infrastructure/pilot/plans.json",
    "infrastructure/pilot/proxy/Dockerfile",
}
ALLOWED = {
    "backend": {".py"},
    "apps": {".ts", ".tsx", ".css", ".json", ".dockerignore", ".txt"},
    "sdk": {".py", ".ts", ".json", ".toml"},
    "infrastructure": {".py", ".sql"},
    "third-party-licenses": {".json", ".txt"},
}
SENSITIVE = re.compile(
    rb"-----BEGIN [^\r\n]*PRIVATE KEY-----|"
    rb"(?:postgres(?:ql)?(?:\+\w+)?|https?)://[^/\s]+:[^/\s]+@|"
    rb"\bais_(?:sess_[\w-]{20,}|[\w-]{43,})|"
    rb"\b(?:api_key|password|secret|access_token)\b['\"]?\s*[:=]\s*['\"][^'\"\r\n]{8,}['\"]",
    re.IGNORECASE,
)


def read_source(root, name):
    parts = name.split("/")
    if name not in ROOT_FILES:
        if (
            len(parts) < 2
            or (parts[0] not in ALLOWED and name not in EXTRA)
            or any(
                not re.fullmatch(r"[a-zA-Z0-9_\[\]-][a-zA-Z0-9_.\[\]-]*", p)
                or p.endswith(".")
                or p.lower() in {"__pycache__", "dist", "node_modules", "tests"}
                or p.lower().startswith("test_")
                for p in parts
            )
        ):
            raise ValueError("invalid source path")
        if name not in EXTRA and Path(name).suffix not in ALLOWED[parts[0]]:
            raise ValueError("invalid source type")
    path = root
    for part in parts:
        path /= part
        if path.is_symlink() or path.is_junction():
            raise ValueError("linked source")
    if not path.resolve(strict=True).is_relative_to(root) or not path.is_file():
        raise ValueError("not a regular project file")
    info = path.stat()
    if info.st_nlink != 1 or info.st_size > 16 * 1024**2:
        raise ValueError("linked or oversized file")
    data = path.read_bytes()
    data.decode("utf-8")
    # psql binds this exact identifier from the runtime environment.
    inspected = data
    if name == "infrastructure/postgres/01-suite.sql":
        inspected = data.replace(b"PASSWORD :'suite_password'", b"PASSWORD :runtime")
    if name == "infrastructure/pilot/db/01-roles.sql":
        for role in (b"owner", b"runtime", b"backup", b"monitor"):
            inspected = inspected.replace(b"PASSWORD :'" + role + b"_pw'", b"PASSWORD :runtime")
    # This address is built from a password file at run time and holds no secret.
    if name == "apps/dashboard/local/stack.py":
        inspected = data.replace(b"suite_admin:{password.read_text()}@", b"runtime@")
    if b"\0" in data or SENSITIVE.search(inspected):
        raise ValueError(f"review sensitive data in {name}")
    return data


def package(root, destination, names=None):
    if names is None:
        names = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if not names or len({n.casefold() for n in names}) != len(names):
        raise ValueError("invalid source manifest")
    # Inspect the exact bytes that will be written, before opening the destination.
    entries = {name: read_source(root.resolve(), name) for name in sorted(names)}
    entries["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in entries.items()
    ).encode()
    with ZipFile(destination, "x") as archive:
        for name, data in entries.items():
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    package(ROOT, cli.parse_args().destination)
