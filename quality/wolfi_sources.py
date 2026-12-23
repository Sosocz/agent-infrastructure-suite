"""Collect corresponding-source APKs for the exact Wolfi packages in a Syft SBOM.

Source APKs are unsigned individually. Authenticate the repository index using
the pinned image's release key, match its control checksum, and verify datahash.
Only public source artifacts are downloaded; missing sources remain visible.
"""

import argparse
import base64
import hashlib
import io
import json
import re
import subprocess
import tarfile
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

BASE = "https://apk.cgr.dev/chainguard/src/x86_64/"
TRUST_IMAGE = (
    "cgr.dev/chainguard/wolfi-base:latest@"
    "sha256:a3d83c66a74e1b56efd55040a69a92e1f7b6d23176636e404379be291b7902f2"
)


def index_records(raw, output):
    parts = []
    remaining = raw
    while remaining:
        inflater = zlib.decompressobj(31)
        body = inflater.decompress(remaining)
        if not inflater.eof:
            raise ValueError("Truncated source index")
        size = len(remaining) - len(inflater.unused_data)
        parts.append((remaining[:size], body))
        remaining = inflater.unused_data
    signatures = []
    index = None
    for compressed, body in parts:
        with tarfile.open(fileobj=io.BytesIO(body), mode="r:") as archive:
            for entry in archive:
                if re.fullmatch(r"\.SIGN\.RSA256\.chainguard-[a-f0-9]{64}\.rsa\.pub", entry.name):
                    signatures.append(
                        (
                            entry.name.removeprefix(".SIGN.RSA256."),
                            archive.extractfile(entry).read(),
                        )
                    )
                elif entry.name == "APKINDEX":
                    index = archive.extractfile(entry).read()
                    signed = compressed
    if index is None:
        raise ValueError("No source index")
    for name, signature in signatures:
        key_bytes = subprocess.check_output(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                TRUST_IMAGE,
                "cat",
                "/etc/apk/keys/" + name,
            ],
            timeout=30,
        )
        try:
            serialization.load_pem_public_key(key_bytes).verify(
                signature, signed, padding.PKCS1v15(), hashes.SHA256()
            )
        except InvalidSignature:
            continue
        (output / name).write_bytes(key_bytes)
        break
    else:
        raise ValueError("Source index signature not verified")
    records = {}
    for block in index.decode().split("\n\n"):
        fields = dict(line.split(":", 1) for line in block.splitlines() if ":" in line)
        if "P" in fields and "V" in fields:
            records[fields["P"], fields["V"]] = fields
    return records, name


def verify_source(path, record):
    """APK v2 index C is SHA-1 of the gzip control member; datahash is SHA-256."""
    if path.stat().st_size != int(record["S"]):
        raise ValueError("Source package size mismatch")
    inflater = zlib.decompressobj(31)
    control = bytearray()
    control_hash = hashlib.sha1(usedforsecurity=False)
    data_hash = hashlib.sha256()
    file_hash = hashlib.sha256()
    with path.open("rb") as stream:
        while not inflater.eof:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                raise ValueError("Truncated source control")
            file_hash.update(chunk)
            control.extend(inflater.decompress(chunk))
            if len(control) > 32 * 1024 * 1024:
                raise ValueError("Oversized source control")
            trailing = inflater.unused_data
            control_hash.update(chunk[: len(chunk) - len(trailing)])
            data_hash.update(trailing)
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            file_hash.update(chunk)
            data_hash.update(chunk)
    if "Q1" + base64.b64encode(control_hash.digest()).decode() != record["C"]:
        raise ValueError("Source control differs from authenticated index")
    with tarfile.open(fileobj=io.BytesIO(control), mode="r:") as archive:
        info = archive.extractfile(".PKGINFO").read().decode()
        fields = dict(line.split(" = ", 1) for line in info.splitlines() if " = " in line)
        if (fields["pkgname"], fields["pkgver"], fields["commit"]) != (
            record["P"],
            record["V"],
            record["c"],
        ):
            raise ValueError("Wrong corresponding source identity")
        if fields["datahash"] != data_hash.hexdigest():
            raise ValueError("Source data hash mismatch")
        if archive.getmember(".melange.yaml").size == 0:
            raise ValueError("Missing build recipe")
    return {
        "sha256": file_hash.hexdigest(),
        "control_checksum": record["C"],
        "data_sha256": fields["datahash"],
    }


def collect(sbom, output):
    output.mkdir(parents=True, exist_ok=True)
    raw = urllib.request.urlopen(BASE + "APKINDEX.tar.gz", timeout=60).read()
    records, signer = index_records(raw, output)
    (output / "APKINDEX.tar.gz").write_bytes(raw)
    sources = {}
    for package in json.loads(sbom.read_text(encoding="utf-8"))["artifacts"]:
        if package["type"] != "apk":
            continue
        metadata = package["metadata"]
        origin = metadata["originPackage"]
        version = package["version"]
        if not re.fullmatch(r"[A-Za-z0-9_.+~-]+", origin) or not re.fullmatch(
            r"[A-Za-z0-9_.+~-]+", version
        ):
            raise ValueError("Invalid APK source identity")
        key = origin + "-source", version
        item = sources.setdefault(
            key,
            {
                "origin": origin,
                "version": version,
                "commit": metadata.get("gitCommitOfApkPort"),
                "packages": [],
            },
        )
        if item["commit"] != metadata.get("gitCommitOfApkPort"):
            raise ValueError("Inconsistent origin build commits")
        item["packages"].append(package["name"])

    def retrieve(pair):
        key, item = pair
        record = records.get(key)
        if not record or record.get("c") != item["commit"]:
            return item | {"status": "source_not_matched"}
        name = f"{key[0]}-{key[1]}.apk"
        path = output / name
        if not path.exists():
            temp = output / (name + ".partial")
            with (
                urllib.request.urlopen(BASE + name, timeout=90) as response,
                temp.open("xb") as stream,
            ):
                for chunk in iter(lambda: response.read(1024 * 1024), b""):
                    stream.write(chunk)
            proof = verify_source(temp, record)
            temp.rename(path)
        else:
            proof = verify_source(path, record)
        return (
            item
            | {"status": "verified", "file": name, "url": BASE + name, "bytes": path.stat().st_size}
            | proof
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        result = list(pool.map(retrieve, sorted(sources.items())))
    report = {"index_sha256": hashlib.sha256(raw).hexdigest(), "signer": signer, "sources": result}
    (output / "sources.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sbom", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = collect(args.sbom, args.output)
    print(
        sum(x["status"] == "verified" for x in report["sources"]),
        "/",
        len(report["sources"]),
        "source origins verified",
    )
