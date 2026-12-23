"""Create separate, reviewed local source distributions. No recursive project walk."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from scripts.source_archive import MANIFEST, ROOT, SENSITIVE, read_source
from scripts.target_inventory import source

COMMON = {"pyproject.toml", "uv.lock"}
GUIDES = {
    "docs/README.md",
    "docs/accounts.md",
    "docs/api-reference.md",
    "docs/T79-C1.md",
    "docs/T83-C1.md",
    "docs/T84-C1.md",
    "docs/T85-C1.md",
    "docs/T86-C1.md",
    "docs/AIS-PULSE.md",
    "docs/certification.md",
    "docs/concepts.md",
    "docs/correctable-knowledge.md",
    "docs/MATRIX.md",
    "docs/T97-STATUS.md",
    "docs/T98-STATUS.md",
    "docs/QUALIFICATION-PRODUCTION.md",
    "docs/finalization.md",
    "docs/distribution.md",
    "docs/mcp.md",
    "docs/analysis-capabilities.md",
    "docs/observer-separation.md",
    "docs/billing-test.md",
    "docs/pricing-cost-model.md",
    "docs/products.md",
    "docs/quickstart.md",
    "docs/sdks.md",
    "docs/PILOTE-PRIVE.md",
    "docs/pilot.md",
    "docs/runbook.md",
    "docs/self-hosting.md",
}
SCHEMAS = {
    "schemas/" + name + ".json"
    for name in (
        "openapi",
        "certificate-v1",
        "certificate-v2",
        "certificate-v3",
        "certificate-v4",
        "certificate-v5",
        "dsse-v1",
        "trust-v1",
        "event-v1",
    )
}
CLIENT = {
    "Dockerfile.client",
    "Dockerfile.client.dockerignore",
    "integrations/remote.py",
    "integrations/oauth.py",
    "integrations/oauth_tenants.py",
    "integrations/transfer/evidence.py",
    "integrations/transfer/latent.py",
    "docs/latent-transfer.md",
    "integrations/transfer/resume.py",
    "integrations/verify/files.py",
    "integrations/verify/criteria.py",
    "integrations/transfer/capture.py",
    "docs/agent-team.md",
    "docs/concepts.md",
} | {
    "integrations/agent_team/" + f + ".py"
    for f in (
        "__init__",
        "bench",
        "collab",
        "cost",
        "hook",
        "provision",
        "run",
        "secret",
        "server",
        "team",
    )
}
SERVICE = {
    "integrations/agent_team/service/" + f
    for f in ("agent-sync.ps1", "supervisor.py", "__init__.py")
} | {
    "Dockerfile.pilot-db",
    "Dockerfile.pilot-db.dockerignore",
    "docker-compose.pilot.yml",
    "integrations/verify/cooperative.py",
    "integrations/verify/recovery.py",
    "docs/qualification.md",
    "docs/t72-execution.md",
    "demos/recover_booking.py",
    "demos/loopback.py",
    "scripts/pilot_isolation.py",
    "research/validation/t72-c3/provider.py",
}


OPERATOR = {
    "integrations/agent_team/" + f + ".py" for f in ("__init__", "enroll", "rotate", "secret")
}


SUPERVISOR = {
    "docs/agent-supervisor.md",
    "integrations/agent_supervisor/__main__.py",
    "integrations/agent_supervisor/providers.py",
}


def sensitive(name, raw):
    # psql substitutes the generated disposable password from its own environment.
    if name == "scripts/pilot_isolation.py":
        raw = raw.replace(b"PASSWORD :'runtime_password'", b"PASSWORD :runtime")
    return SENSITIVE.search(raw)


def extra(root, name):
    if name not in CLIENT | SERVICE | GUIDES | SCHEMAS | OPERATOR | SUPERVISOR:
        raise ValueError("unapproved file")
    path = root
    for part in name.split("/"):
        path = path / part
        if path.is_symlink() or path.is_junction():
            raise ValueError("linked file")
    if (
        not path.is_file()
        or path.stat().st_nlink != 1
        or path.stat().st_size > 16 * 1024**2
        or not path.resolve().is_relative_to(root)
    ):
        raise ValueError("not a regular input")
    raw = path.read_bytes()
    raw.decode("utf-8")
    if b"\0" in raw or sensitive(name, raw):
        raise ValueError("review sensitive data in " + name)
    return raw


def bundle(kind):
    if kind not in {"client", "server"}:
        raise ValueError("unknown bundle")
    names = json.loads(MANIFEST.read_text(encoding="utf-8"))
    prefixes = (
        ("sdk/",)
        if kind == "client"
        else ("backend/", "infrastructure/migrations/", "infrastructure/postgres/")
    )
    base = COMMON | {n for n in names if n.startswith((*prefixes, "third-party-licenses/"))}
    if kind == "server":
        base.update({"Dockerfile", ".dockerignore", "alembic.ini"})
    entries = {n: read_source(ROOT, n) for n in sorted(base)}
    if kind == "server":
        # Windows checkouts can use CRLF. Normalize only the derived Compose file.
        compose = read_source(ROOT, "docker-compose.yml").replace(b"\r\n", b"\n")
        before, marker, rest = compose.partition(b"\n  dashboard:\n")
        _, volumes, tail = rest.partition(b"\nvolumes:\n")
        if not marker or not volumes or b"apps/dashboard" in before + tail:
            raise ValueError("review Compose structure before packaging")
        entries["docker-compose.yml"] = before + volumes + tail
    additions = GUIDES | SCHEMAS | SUPERVISOR | (CLIENT if kind == "client" else SERVICE | OPERATOR)
    entries.update({n: extra(ROOT, n) for n in additions})
    if kind == "client":
        # Derive a standalone TypeScript lock from the workspace without including dashboard code.
        workspace = json.loads(read_source(ROOT, "package-lock.json"))
        sdk = json.loads(entries["sdk/typescript/package.json"])
        top = {k: sdk[k] for k in ("name", "version", "devDependencies", "engines")}
        ts = workspace["packages"]["node_modules/typescript"]
        if ts.get("dependencies") or not ts["integrity"].startswith("sha512-"):
            raise ValueError("review TypeScript lock")
        lock = {
            "name": sdk["name"],
            "version": sdk["version"],
            "lockfileVersion": 3,
            "requires": True,
            "packages": {"": top, "node_modules/typescript": ts},
        }
        entries["sdk/typescript/package-lock.json"] = (json.dumps(lock, indent=2) + "\n").encode()
    # Retain guides for both archives. Never ship service crash demos with the client.
    if kind == "client":
        entries["docs/agent-team.md"] = entries["docs/agent-team.md"].replace(
            b"[demos/agent-sync-team](../demos/agent-sync-team/)",
            b"available in the development repository",
        )
    for name, raw in entries.items():
        if sensitive(name, raw) and name != "infrastructure/postgres/01-suite.sql":
            raise ValueError("sensitive content detected in " + name)
    if len({n.casefold() for n in entries}) != len(entries):
        raise ValueError("colliding paths")
    source(entries, kind)
    entries["SHA256SUMS"] = "".join(
        f"{sha256(entries[n]).hexdigest()}  {n}\n" for n in sorted(entries)
    ).encode()
    return entries


def write(kind, destination):
    entries = bundle(kind)
    with ZipFile(destination, "x") as archive:
        for name in sorted(entries):
            meta = ZipInfo(name)
            meta.create_system = 3
            meta.external_attr = 0o100644 << 16
            archive.writestr(meta, entries[name], compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(destination) as archive:
        if archive.namelist() != sorted(entries) or any(
            archive.read(k) != v for k, v in entries.items()
        ):
            raise ValueError("archive verification failed")
    return sha256(destination.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    folder = parser.parse_args().directory
    folder.mkdir(exist_ok=True, parents=True)
    for kind in ("client", "server"):
        path = folder / f"ais-v6-{kind}.zip"
        print(write(kind, path), path)
