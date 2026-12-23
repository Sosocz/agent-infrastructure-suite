"""T68 independent artifact checks. Read local archives and optionally pinned Docker images.

Use python -m research.validation.t68_crosscheck --docker from the repository root.
No network request, container creation, execution of target binaries or filesystem extraction.
"""

import argparse
import gzip
import json
import posixpath
import re
import subprocess
import sys
import tarfile
from collections import Counter, defaultdict
from importlib.metadata import distribution
from io import BytesIO
from pathlib import Path, PurePosixPath

from research.validation import t68
from research.validation.t68 import SITE, check, digest, unpack

T71 = "1afc4f897f0b535941c096d56c62f835197f71bdb938c37342bd1b50112029fb"
TRACE = Path("research/validation/t68-c2")
ELF_TOOL = Path(".local/codex2-tools/pyelftools-0.32-py3-none-any.whl")
WHEELS = Path(".local/t65/wheels")
NATIVE = re.compile(r"\.so(?:\.\d+)*$|\.node$|^usr/local/bin/(uv|node|python3\.\d+)$")
NOTICE = re.compile(r"(?i)(?:^|/)(?:licen[cs]e|copying|notice|copyright)(?:[._-].*)?$")
SOURCE = (
    "absl-py",
    "pandas",
    "pygments",
    "pyjwt",
    "python-dateutil",
    "pywin32",
    "sqlalchemy",
    "sse-starlette",
)
C3 = {
    "base": "sha256:271f8b8c026ecba293bc4f3c7a0c4e6bd27e2bec2d2213ec6de1b02e3407a055",
    "topology": "sha256:c95f97c898a9dc005663389525021618bcfe8cdd9b04ea8c43b002f3462df1d7",
}


def elf_facts(data):
    from elftools.elf.elffile import ELFFile

    elf = ELFFile(BytesIO(data))
    tags = [tag for segment in elf.iter_segments(type="PT_DYNAMIC") for tag in segment.iter_tags()]
    sonames = [tag.soname for tag in tags if tag.entry.d_tag == "DT_SONAME"]
    check(len(sonames) <= 1, "conflicting SONAME")
    return {
        "soname": sonames[0] if sonames else None,
        "needed": [tag.needed for tag in tags if tag.entry.d_tag == "DT_NEEDED"],
    }


def apply_layer(view, stream):
    """Overlay metadata only. Whiteouts hide lower entries, never same-layer additions."""
    pending = {}
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        for entry in archive:
            path = PurePosixPath(entry.name)
            check(not path.is_absolute() and ".." not in path.parts, "invalid archive entry")
            label = str(path)
            if path.name.startswith(".wh."):
                if path.name == ".wh..wh..opq":
                    target = path.parent
                else:
                    target = path.with_name(path.name[4:])
                    view.pop(str(target), None)
                for key in list(view):
                    if PurePosixPath(key).is_relative_to(target):
                        del view[key]
                continue
            if entry.issym() or entry.islnk():
                pending[label] = {"target": entry.linkname, "symlink": entry.issym()}
            elif entry.isfile():
                # Keep only hashes, dynamic metadata and link targets in the transient view.
                with archive.extractfile(entry) as handle:
                    data = handle.read()
                result = {"sha256": digest(data)}
                if data.startswith(b"\x7fELF"):
                    result.update(elf_facts(data))
                pending[label] = result
            elif entry.isdir():
                view.pop(label, None)
    view.update(pending)


def resolve(view, name):
    """Follow POSIX links within the virtual image only. Never open a host path."""
    pending = name
    seen = set()
    for _ in range(41):
        if pending in seen:
            return None
        seen.add(pending)
        parts = pending.split("/")
        for i in range(len(parts)):
            path = "/".join(parts[: i + 1])
            row = view.get(path)
            if row and "target" in row:
                base = posixpath.dirname(path) if row["symlink"] else ""
                target = posixpath.join("/", base, row["target"], *parts[i + 1 :])
                pending = posixpath.normpath(target).lstrip("/")
                break
        else:
            return pending if "sha256" in view.get(pending, {}) else None
    return None


def docker_view(identity):
    """Read an immutable local image with docker image save. No create/run/export/pull."""
    raw = subprocess.check_output(["docker", "image", "inspect", identity])
    (meta,) = json.loads(raw)
    check(
        meta["Id"] == identity and meta["Architecture"] == "amd64" and meta["Os"] == "linux",
        "incorrect local image",
    )
    blobs = {}
    with subprocess.Popen(["docker", "image", "save", identity], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|*") as archive:
            for entry in archive:
                if entry.isfile():
                    path = entry.name.removeprefix("./")
                    check(path not in blobs, "duplicate blob")
                    blob = archive.extractfile(entry).read()
                    if path.startswith("blobs/sha256/"):
                        check(
                            digest(blob) == path.rsplit("/", 1)[-1], "invalid image content digest"
                        )
                    blobs[path] = blob
        proc.stdout.read()
        check(proc.wait() == 0, "docker image save failed")
    (manifest,) = json.loads(blobs["manifest.json"])
    config = json.loads(blobs[manifest["Config"]])
    layer_ids = meta["RootFS"]["Layers"]
    check(config["rootfs"]["diff_ids"] == layer_ids, "image layers")
    view = {}
    for layer, expected in zip(manifest["Layers"], layer_ids, strict=True):
        raw = blobs[layer]
        data = gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw
        check("sha256:" + digest(data) == expected, "mismatched layer")
        apply_layer(view, BytesIO(data))
        del data
    return view


def dynamic(view, inventory):
    """Names are candidate paths and ELF identities. Loader precedence is outside scope."""
    for category in ("native_sha256", "notice_sha256"):
        expected = inventory[category]
        for name, value in expected.items():
            check(view.get(name, {}).get("sha256") == value, f"wrong {category} {name}")
    regular = {p for p, v in view.items() if "sha256" in v}
    native = {p for p in regular if NATIVE.search(p)}
    notices = {p for p in regular if NOTICE.search(p) or ".dist-info/licenses/" in p}
    check(native == inventory["native_sha256"].keys(), "native path set mismatch")
    check(notices == inventory["notice_sha256"].keys(), "notice path set mismatch")
    needed = Counter()
    libraries = defaultdict(list)
    for name in sorted(native):
        row = view[name]
        needed.update(row.get("needed", ()))
        if row.get("soname"):
            libraries[row["soname"]].append(name)
    paths = defaultdict(list)
    for name in sorted(view):
        key = posixpath.basename(name)
        if key in needed:
            final = resolve(view, name)
            if final and "soname" in view[final]:
                paths[key].append({"path": name, "target": final, "soname": view[final]["soname"]})
    links = {
        label: {"uses": count, "named_paths": paths[label], "declared": libraries[label]}
        for label, count in sorted(needed.items())
    }
    extra = {k: v["sha256"] for k, v in view.items() if "soname" in v and k not in native}
    absent = sorted(k for k in needed if not paths[k])
    unresolved = {
        dep: sorted(p for p in native if dep in view[p].get("needed", ())) for dep in absent
    }
    outside_needed = {d for p in extra for d in view[p]["needed"]}
    outside_missing = sorted(
        outside_needed
        - {
            posixpath.basename(k)
            for k in view
            if posixpath.basename(k) in outside_needed
            and "soname" in view.get(resolve(view, k), {})
        }
    )
    return {
        "image": inventory["image"],
        "regular_native": len(native),
        "regular_notices": len(notices),
        "elf_in_inventory": sum("soname" in view[p] for p in native),
        "elf_outside_inventory": len(extra),
        "extra_elf_sha256": extra,
        "extra_missing_names": outside_missing,
        "needed": sum(needed.values()),
        "distinct_needed": len(needed),
        "without_named_elf": unresolved,
        "multiple_candidates": sorted(k for k in needed if len(paths[k]) > 1),
        "link_only": sorted(
            k for k in needed if paths[k] and all(x["path"] != x["target"] for x in paths[k])
        ),
        "names": links,
    }


def live_inventory(images):
    records = {}
    for profile, evidence in images.items():
        historical = dynamic(docker_view(evidence["image"]), evidence)
        other = dynamic(docker_view(C3[profile]), evidence | {"image": C3[profile]})
        check(historical | {"image": C3[profile]} == other, f"C3 image drift {profile}")
        records[profile] = historical | {"second_image_checked": C3[profile]}
    return records


def sections(raw):
    parts = re.split(r"(?m)(?=^===== (?:pypi|npm):)", raw.decode())[1:]
    result = {s.split(" | ", 1)[0][6:]: s for s in parts}
    check(len(parts) == len(result), "duplicated source component")
    return result


def sources(old, new):
    sbom = "third-party-licenses/sbom.cdx.json"
    notices = "third-party-licenses/NOTICES.txt"
    current = sections(Path(notices).read_bytes())
    components = {c["bom-ref"]: c for c in json.loads(Path(sbom).read_bytes())["components"]}
    check(components.keys() == current.keys() and len(current) == 135, "source registry")
    extra = {}
    for package in SOURCE:
        info = distribution(package)
        ref = f"pypi:{package}@{info.version}"
        (path,) = [
            p
            for p in info.files
            if ".dist-info/licenses/" in str(p)
            and not re.search(r"licen[cs]e|copying|notice", p.name, re.IGNORECASE)
        ]
        raw = Path(info.locate_file(path)).read_bytes()
        content = raw.decode("utf-8").replace("\r\n", "\n").strip()
        check(content and content in current[ref], ref)
        extra[ref] = {"path": str(path), "sha256": digest(raw), "targets": []}
    reports = {}
    for profile in ("client", "server"):
        name = f"ais-v6-{profile}.zip"
        a, b = unpack(old[name]), unpack(new[name])
        path = Path("dist/t72-candidate", name)
        candidate = unpack(path.read_bytes())
        for field in (sbom, notices, "uv.lock"):
            check(b[field] == candidate[field], f"T72 {field}")
        check(
            a["uv.lock"] == b["uv.lock"] == Path("uv.lock").read_bytes(), "locked source versions"
        )
        previous, revised = sections(a[notices]), sections(b[notices])
        check(previous.keys() == revised.keys(), "source dependency set")
        refs = {c["bom-ref"]: c for c in json.loads(b[sbom])["components"]}
        check(
            refs.keys() == revised.keys()
            and all(v == components[k] and revised[k] == current[k] for k, v in refs.items()),
            name,
        )
        changed = sorted(k for k in previous if previous[k] != revised[k])
        check(set(changed) == extra.keys() & revised.keys(), "source notice changes")
        for key in changed:
            extra[key]["targets"].append(profile)
        reports[profile] = {
            "refs": len(refs),
            "changed": changed,
            "t72_sha256": digest(path.read_bytes()),
        }
    return {
        "components": len(current),
        "notices_sha256": digest(Path(notices).read_bytes()),
        "sbom_sha256": digest(Path(sbom).read_bytes()),
        "extra": extra,
        "profiles": reports,
    }


def wheel_sonames():
    refs = unpack(Path("research/t65/AIS-T65-native.zip").read_bytes(), checksums=False)
    scans = json.loads(refs["native-scan.json"])
    from zipfile import ZipFile

    names = {}
    for scan in scans:
        with ZipFile(WHEELS / scan["file"]) as z:
            for row in scan["native"]:
                data = z.read(row["name"])
                check(row["sha256"] == digest(data), row["name"])
                facts = elf_facts(data)
                saved = [
                    line.split("[", 1)[1].split("]", 1)[0]
                    for line in row["dynamic"]
                    if "(SONAME)" in line
                ]
                name = facts["soname"]
                check(saved == ([name] if name else []), row["name"])
                names[row["name"]] = {
                    "soname": name,
                    "needed": len(facts["needed"]),
                    "build_id": bool(row["build_id"]),
                }
    check(len(names) == 206, "wrong wheel ELF count")
    return names


def artifacts():
    old, declared = t68.review(WHEELS)
    check(old == json.loads(Path("research/finalization/t68.json").read_bytes()), "C3 replay")
    check(
        declared == unpack(Path("research/finalization/t68-notices.zip").read_bytes()), "C3 notices"
    )
    a = unpack(Path("dist/AIS-T65-API-MCP.zip").read_bytes())
    raw = Path("dist/AIS-T71-API-MCP.zip").read_bytes()
    check(digest(raw) == T71, "T71 archive hash")
    b = unpack(raw)
    check(declared == unpack(b["wheel-notices.zip"]), "wheel declarations")
    stats = {
        "t65": t68.RELEASE,
        "t71": T71,
        "t65_native": t68.NATIVE,
        "pyelftools": t68.TOOL,
        "wheel_totals": {
            key: sum(w[key] for w in old["wheels"].values())
            for key in ("elf", "build_ids", "needed", "records", "declared_notices")
        },
        "sources": sources(a, b),
        "images": {},
    }
    images = {}
    missing = []
    for profile in ("base", "topology"):
        before, _ = t68.read_image(a, profile)
        after, _ = t68.read_image(b, profile)
        images[profile] = after
        check(
            before["image"] == after["image"] and before["native_sha256"] == after["native_sha256"],
            profile,
        )
        notices = after["notice_sha256"]
        prior = before["notice_sha256"]
        check(prior.items() <= notices.items(), "lost notice")
        matches = 0
        for key, data in declared.items():
            package, path = key.split("/", 1)
            if profile == "base" and package != "psycopg-binary":
                continue
            check(digest(data) == notices[SITE + path], path)
            matches += 1
            if SITE + path not in prior:
                missing.append(
                    {
                        "path": path,
                        "sha256": digest(data),
                        "profile": profile,
                        "other_t65_path_had_same_bytes": digest(data) in prior.values(),
                    }
                )
        cdx = json.loads(b[profile + ".cdx.json"])
        stats["images"][profile] = {
            "image": after["image"],
            "native": len(after["native_sha256"]),
            "notices": len(notices),
            "unique_notice_hashes": len(set(notices.values())),
            "new_paths": sorted(notices.keys() - prior.keys()),
            "declared_matches": matches,
            "sbom_components": len(cdx["components"]),
        }
    check(len(missing) == 16, "historical gaps")
    stats["restored"] = missing
    names = wheel_sonames()
    stats["wheel_sonames"] = sum(x["soname"] is not None for x in names.values())
    stats["without_build_id"] = sorted(k for k, x in names.items() if not x["build_id"])
    return stats, images, names


def save(name, value, folder):
    # Reproduction in a second directory is safe. Report paths are immutable once written.
    path = folder / name
    data = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    if path.exists():
        check(path.read_bytes() == data, f"existing evidence differs {path}")
    else:
        with path.open("xb") as file:
            file.write(data)
    print(path, digest(data), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", action="store_true")
    parser.add_argument("--out", type=Path, default=TRACE)
    args = parser.parse_args()
    check(digest(ELF_TOOL.read_bytes()) == t68.TOOL, "unexpected tool")
    sys.path.insert(0, str(ELF_TOOL.resolve()))
    stats, images, names = artifacts()
    args.out.mkdir(parents=True, exist_ok=True)
    save("results.json", stats, args.out)
    save("wheel-checks.json", names, args.out)
    if args.docker:
        save("aliases.json", live_inventory(images), args.out)


if __name__ == "__main__":
    main()
