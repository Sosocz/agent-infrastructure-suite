"""Offline T65 replay. Read ZIPs in memory, compare ELF metadata, retain wheel notices."""

import argparse
import base64
import csv
import json
import re
import sys
import tomllib
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

TOOL = "013df952a006db5e138b1edf6d8a68ecc50630adbd0d83a2d41e7f846163d738"
NATIVE = "beeebff89c702dd309f1e432d221adb7683d692424620bd1962eb728be26f80c"
RELEASE = "dfe8ca3f9b04b505088875a1767aeb5bd70ac4637331e490a4b6f2f0f2c3925d"
SITE = "srv/.venv/lib/python3.13/site-packages/"


def check(ok, label):
    if not ok:
        raise ValueError(label)


def digest(raw):
    return sha256(raw).hexdigest()


def unpack(raw, checksums=True):
    with ZipFile(BytesIO(raw)) as z:
        names = z.namelist()
        check(len(names) == len(set(names)), "duplicate entry")
        members = {n: z.read(n) for n in names}
    if checksums:
        lines = members.pop("SHA256SUMS").decode().splitlines()
        expected = sorted(f"{digest(data)}  {name}" for name, data in members.items())
        check(sorted(lines) == expected, "checksum set mismatch")
    return members


def write_notices(files, output):
    entries = files | {
        "SHA256SUMS": "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode()
    }
    with ZipFile(output, "x") as z:
        for name in sorted(entries):
            meta = ZipInfo(name)
            meta.create_system = 3
            meta.external_attr = 0o100644 << 16
            z.writestr(meta, entries[name], compress_type=ZIP_DEFLATED, compresslevel=9)
    check(unpack(output.read_bytes()) == files, "notice archive mismatch")


def inspect_elf(raw, row):
    from elftools.elf.elffile import ELFFile

    elf = ELFFile(BytesIO(raw))
    label = row["name"]
    check("build_id_error" not in row and "dynamic_error" not in row, label)
    check(elf.header.e_machine == "EM_X86_64" and elf.elfclass == 64, label)
    needed = [
        tag.needed
        for segment in elf.iter_segments(type="PT_DYNAMIC")
        for tag in segment.iter_tags("DT_NEEDED")
    ]
    recorded = [x.split("[", 1)[1].split("]", 1)[0] for x in row["dynamic"] if "(NEEDED)" in x]
    check(needed == recorded, f"DT_NEEDED {label}")
    ids = [
        note.n_desc
        for segment in elf.iter_segments(type="PT_NOTE")
        for note in segment.iter_notes()
        if note.n_type == "NT_GNU_BUILD_ID"
    ]
    check(ids == re.findall(r"Build ID: ([0-9a-f]+)", " ".join(row["build_id"])), label)
    return len(needed), len(ids)


def verify_wheel(raw, scan, verified):
    notices = {}
    counts = {"records": 0, "elf": 0, "needed": 0, "build_ids": 0}
    files = {r["name"]: r for r in scan["native"]}
    check(len(files) == len(scan["native"]) and files.keys() == verified.keys(), scan["file"])
    with ZipFile(BytesIO(raw)) as z:
        names = [e.filename for e in z.infolist() if not e.is_dir()]
        (record,) = [p for p in names if p.endswith(".dist-info/RECORD")]
        directory = record.rsplit("/", 1)[0]
        msg = BytesParser().parsebytes(z.read(directory + "/METADATA"), headersonly=True)
        declared = {directory + "/licenses/" + f for f in msg.get_all("License-File", [])}
        rows = list(csv.reader(StringIO(z.read(record).decode())))
        check(sorted(r[0] for r in rows) == sorted(names) and len(set(names)) == len(names), record)
        for path, checksum, size in rows:
            if path == record:
                check(not checksum and not size, path)
                continue
            data = z.read(path)
            encoded = base64.urlsafe_b64encode(sha256(data).digest()).decode().rstrip("=")
            check(checksum == "sha256=" + encoded and int(size) == len(data), path)
            counts["records"] += 1
            if path in declared:
                notices[path] = data
            if data.startswith(b"\x7fELF"):
                row = files.pop(path)
                check(row["sha256"] == digest(data) == verified[path], path)
                needed, ids = inspect_elf(data, row)
                counts["needed"] += needed
                counts["build_ids"] += ids
                counts["elf"] += 1
        check(not files and declared == notices.keys() and declared, record)
    return counts, notices


def read_image(outer, profile):
    evidence = json.loads(outer[profile + ".evidence.json"])
    notices = unpack(outer[profile + ".notices.zip"], checksums=False)
    digests = set(evidence["notice_sha256"].values())
    check(notices.keys() == {d + ".txt" for d in digests}, profile)
    for name, raw in notices.items():
        check(name == digest(raw) + ".txt", name)
    previous = Path("dist/t64-inventories", profile + ".evidence.json")
    t64 = json.loads(previous.read_bytes())
    check(t64["native_sha256"] == evidence["native_sha256"], profile)
    return evidence, t64["image"]


def source(raw):
    entries = unpack(raw)
    sbom = json.loads(entries["third-party-licenses/sbom.cdx.json"])
    notices = entries["third-party-licenses/NOTICES.txt"].decode()
    refs = sorted(c["bom-ref"] for c in sbom["components"])
    check(sorted(re.findall(r"^===== (\S+) \| ", notices, re.MULTILINE)) == refs, "source sections")
    check("No local notice text" not in notices, "source notice missing")
    return entries["uv.lock"], {"files": len(entries), "refs": len(refs)}


def review(folder):
    native = Path("research/t65/AIS-T65-native.zip").read_bytes()
    release = Path("dist/AIS-T65-API-MCP.zip").read_bytes()
    check(digest(native) == NATIVE and digest(release) == RELEASE, "unexpected T65 artifacts")
    outer = unpack(release)
    refs = {k: json.loads(v) for k, v in unpack(native, checksums=False).items()}
    targets = refs["wheel-targets.json"]
    scans = {s["file"]: s for s in refs["native-scan.json"]}
    wheels = refs["native.json"]["wheels"]
    check(
        {t["project"] for t in targets}
        == wheels.keys()
        == {"numpy", "ortools", "pandas", "psycopg-binary"},
        "wheel set",
    )
    check(len(targets) == len(scans) == len(refs["native-scan.json"]) == 4, "duplicates")
    summary = {
        "release": RELEASE,
        "native": NATIVE,
        "tool": TOOL,
        "images": {},
        "sources": {},
        "wheels": {},
    }
    lock = None
    for name in ("server", "client"):
        data, info = source(outer[f"ais-v6-{name}.zip"])
        check(lock in (None, data), "different locks")
        lock = data
        summary["sources"][name] = info
    packages = {p["name"]: p for p in tomllib.loads(lock.decode())["package"]}
    images = {}
    for profile in ("base", "topology"):
        image, old_id = read_image(outer, profile)
        check(old_id == refs["image-ids.json"][profile], "image ID")
        images[profile] = image
        summary["images"][profile] = {
            "id": image["image"],
            "platform": image["platform"],
            "native": len(image["native_sha256"]),
            "notice_paths": len(image["notice_sha256"]),
            "unique_notices": len(set(image["notice_sha256"].values())),
        }

    all_notices = {}
    for t in targets:
        name, file = t["project"], t["filename"]
        pkg = packages[name]
        scan, row = scans[file], wheels[name]
        check(t["version"] == pkg["version"] and file == t["url"].rsplit("/", 1)[1], file)
        (entry,) = [w for w in pkg["wheels"] if w["url"] == t["url"]]
        raw = (folder / file).read_bytes()
        check(entry == row["lock"] and entry["hash"] == "sha256:" + digest(raw), file)
        check(t["sha256"] == digest(raw) == scan["sha256"], file)
        counts, notices = verify_wheel(raw, scan, row["verified"])
        for path, data in notices.items():
            all_notices[name + "/" + path] = data
        counts["declared_notices"] = len(notices)
        counts["missing"] = {}
        profiles = ["base", "topology"] if name == "psycopg-binary" else ["topology"]
        check(sorted(row["targets"]) == profiles, name)
        for profile in profiles:
            image = images[profile]
            for k, v in row["verified"].items():
                check(image["native_sha256"].get(SITE + k) == v, k)
            found = image["notice_sha256"]
            missing = []
            for path, data in sorted(notices.items()):
                if SITE + path not in found:
                    missing.append(
                        {"path": path, "bytes_elsewhere": digest(data) in found.values()}
                    )
                else:
                    check(digest(data) == found[SITE + path], path)
            counts["missing"][profile] = missing
        summary["wheels"][name] = counts
    return summary, all_notices


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tool", type=Path, default=Path(".local/codex2-tools/pyelftools-0.32-py3-none-any.whl")
    )
    parser.add_argument("--wheels", type=Path, default=Path(".local/t65/wheels"))
    parser.add_argument("--notices", type=Path)
    args = parser.parse_args()
    check(digest(args.tool.read_bytes()) == TOOL, "pyelftools hash mismatch")
    sys.path.insert(0, str(args.tool.resolve()))
    summary, files = review(args.wheels)
    if args.notices:
        write_notices(files, args.notices)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
