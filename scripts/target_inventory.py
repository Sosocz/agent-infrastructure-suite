"""Offline target inventories. Evidence for review, never a license clearance."""

import argparse
import json
import re
import subprocess
import tarfile
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.inventory import declared_licenses

ROOT = Path(__file__).resolve().parents[1]
SBOM = "third-party-licenses/sbom.cdx.json"
NOTICES = "third-party-licenses/NOTICES.txt"


def source(entries, kind):
    # Include conditional dependencies across supported platforms, even on Windows.
    args = (
        ["--only-group", "client"]
        if kind == "client"
        else ["--no-dev", "--extra", "topology", "--extra", "observer"]
    )
    lines = subprocess.check_output(
        [
            "uv",
            "export",
            "--locked",
            "--offline",
            "--no-emit-project",
            "--no-header",
            "--no-hashes",
            "--no-annotate",
            *args,
        ],
        cwd=ROOT,
        text=True,
    )
    refs = set()
    for line in lines.splitlines():
        name, version = line.split(";", 1)[0].strip().split("==")
        refs.add("pypi:" + name + "@" + version)
    if kind == "client":
        lock = json.loads(entries["sdk/typescript/package-lock.json"])
        refs.add("npm:typescript@" + lock["packages"]["node_modules/typescript"]["version"])
    bom = json.loads(entries[SBOM])
    components = [c for c in bom["components"] if c["bom-ref"] in refs]
    if refs != {c["bom-ref"] for c in components}:
        raise ValueError(refs - {c["bom-ref"] for c in components})
    bom["components"] = components
    sections = re.split(r"(?m)(?=^===== (?:pypi|npm):)", entries[NOTICES].decode())[1:]
    texts = {s.split(" | ", 1)[0][6:]: s for s in sections}
    scope = (
        "client group + SDK compiler" if kind == "client" else "server base + topology + observer"
    )
    entries[SBOM] = (json.dumps(bom, indent=2, ensure_ascii=False) + "\n").encode()
    entries[NOTICES] = (
        f"Source dependency scope: {scope}. Includes conditional dependencies. No image or wheel clearance.\n\n"
        + "".join(texts[r] for r in sorted(refs))
    ).encode()


def is_notice(path):
    return (
        path.startswith("usr/share/licenses/")
        or ".dist-info/licenses/" in path
        or bool(re.search(r"(?i)(?:^|/)(?:licen[cs]e|copying|notice|copyright)(?:[._-].*)?$", path))
    )


def image_inventory(tag, output):
    def docker(*args):
        return subprocess.check_output(["docker", *args], text=True).strip()

    meta = json.loads(docker("image", "inspect", tag))[0]
    image = meta["Id"]
    container = docker("create", "--network", "none", image)
    packages = {}
    native = {}
    native_links = {}
    notices = {}
    required = set()

    def add(family, name, ver, license=None):
        if not name or not ver:
            return
        ref = f"{family}:{name}@{ver}"
        item = {"type": "library", "name": name, "version": ver, "bom-ref": ref}
        if isinstance(license, str) and license:
            item["licenses"] = [{"license": {"name": license}}]
        packages[ref] = item

    try:
        with (
            subprocess.Popen(["docker", "export", container], stdout=subprocess.PIPE) as proc,
            tarfile.open(fileobj=proc.stdout, mode="r|") as archive,
            ZipFile(output.with_suffix(".notices.zip"), "x", compression=ZIP_DEFLATED) as bundle,
        ):
            for member in archive:
                path = member.name.removeprefix("./")
                if member.issym() and re.search(r"\.so(?:\.\d+)*$", path):
                    native_links[path] = member.linkname
                if not member.isfile():
                    continue

                def read(member=member):
                    return archive.extractfile(member).read()

                if is_notice(path):
                    raw = read()
                    digest = sha256(raw).hexdigest()
                    if digest not in notices.values():
                        bundle.writestr(digest + ".txt", raw)
                    notices[path] = digest
                elif path.endswith(".dist-info/METADATA"):
                    msg = BytesParser().parsebytes(read(), headersonly=True)
                    required.update(declared_licenses(msg, path.rsplit("/", 1)[0]))
                    add(
                        "pypi",
                        msg["Name"],
                        msg["Version"],
                        msg["License-Expression"] or msg["License"],
                    )
                elif "/node_modules/" in path and path.endswith("/package.json"):
                    obj = json.loads(read())
                    add("npm", obj.get("name"), obj.get("version"), obj.get("license"))
                elif path in (
                    "var/lib/dpkg/status",
                    "lib/apk/db/installed",
                    "usr/lib/apk/db/installed",
                ):
                    for record in read().decode().split("\n\n"):
                        fields = {
                            k: v.strip()
                            for line in record.splitlines()
                            if not line.startswith(" ") and ":" in line
                            for k, v in [line.split(":", 1)]
                        }
                        if "Package" in fields:
                            add("deb", fields["Package"], fields.get("Version"))
                        elif "P" in fields:
                            add("apk", fields["P"], fields.get("V"), fields.get("L"))
                elif re.search(
                    r"\.so(?:\.\d+)*$|\.node$|^usr/(?:local/)?bin/(uv|node|python3\.\d+|postgres|psql|initdb|pg_[a-z_]+)$",
                    path,
                ):
                    native[path] = sha256(read()).hexdigest()
            if proc.wait() != 0:
                raise RuntimeError("export failed")
        missing = required - notices.keys()
        if missing:
            raise ValueError(f"Missing declared license files: {sorted(missing)}")
        for path, command in [("usr/local/bin/uv", "uv"), ("usr/local/bin/node", "node")]:
            if path in native:
                version = docker(
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--read-only",
                    "--entrypoint",
                    "/" + path,
                    image,
                    "--version",
                ).split()
                add("runtime", command, version[1] if command == "uv" else version[0])
        python = next(
            (p for p in native if re.fullmatch(r"usr/(?:local/)?bin/python3\.\d+", p)), None
        )
        if python:
            add(
                "runtime",
                "python",
                docker(
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--read-only",
                    "--entrypoint",
                    "/" + python,
                    image,
                    "--version",
                ).split()[1],
            )
        if "usr/local/bin/postgres" in native:
            add(
                "runtime",
                "postgresql",
                docker(
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--read-only",
                    "--entrypoint",
                    "/usr/local/bin/postgres",
                    image,
                    "--version",
                ).split()[-1],
                "PostgreSQL",
            )
        if not packages or not native:
            raise ValueError("empty inventory")
        evidence = {
            "image": image,
            "target": tag,
            "platform": meta["Os"] + "/" + meta["Architecture"],
            "native_sha256": native,
            "native_links": native_links,
            "notice_sha256": notices,
        }
        output.with_suffix(".evidence.json").write_text(
            json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8"
        )
        bom = {
            "bomFormat": "CycloneDX",
            "specVersion": "1.5",
            "version": 1,
            "components": [packages[k] for k in sorted(packages)],
        }
        output.with_suffix(".cdx.json").write_text(json.dumps(bom, indent=2), encoding="utf-8")
        print(tag, len(packages), len(native), len(notices), flush=True)
    finally:
        docker("rm", container)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument("output", type=Path)
    opt = parser.parse_args()
    image_inventory(opt.tag, opt.output)
