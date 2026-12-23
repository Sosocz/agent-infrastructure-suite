"""Inventaire AIS hors ligne. Aucun nom issu d'un ZIP ne sert à ouvrir un fichier local."""

import argparse
import io
import json
import re
import stat
import subprocess
import zipfile
import zlib
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOWNLOAD = re.compile(
    r"(?:ais[-_].+\.(?:zip|md|json|py)|BILAN_(?:DEMO|FONDAMENTAL|.+_ASTRA)\.(?:md|zip)"
    r"|(?:RELAIS_CODEX_AIS_ULTRA|NOTE-V6-PROVISOIRE|RESULTATS_A_LIRE)\.md)",
    re.IGNORECASE,
)
MANIFEST = re.compile(
    r"(?:SHA256SUMS|.+\.sha256|MANIFESTE_SHA256\.txt|MANIFEST\.json)", re.IGNORECASE
)
LIMIT = 64 << 20


def digest(blob):
    return sha256(blob).hexdigest()


def safe_name(name):
    return (
        isinstance(name, str)
        and not re.search(r"[:\\\x00-\x1f]", name)
        and all(part.rstrip(" .") == part and part for part in name.split("/"))
    )


def entries(name, data):
    text = data.decode("utf-8-sig")
    if name.lower().endswith(".json"):
        for item in json.loads(text)["files"]:
            yield item["sha256"], item["path"]
    else:
        for line in text.splitlines():
            if line.strip():
                match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](.+)", line)
                if not match:
                    raise ValueError("format de somme inconnu")
                yield match.groups()


def manifest(name, data, hashes):
    prefix = name.removesuffix(name.split("/")[-1])
    # Ces listes historiques emploient des chemins relatifs à la racine du dépôt.
    if prefix in (
        "research/finalization/c3/",
        "research/finalization/c3-infrastructure/",
        "research/validation/t73-c2/",
    ):
        prefix = ""
    elif prefix == "03-EVALUATION/qualification_ref/":
        prefix = "03-EVALUATION/"
    covered = set()
    errors = []
    try:
        for expected, member in entries(name, data):
            if not safe_name(member) or not re.fullmatch("[0-9a-fA-F]{64}", expected):
                raise ValueError("entrée invalide")
            target = prefix + member
            if target == name or target in covered:
                errors.append(["duplicate_or_self", target])
            elif target not in hashes:
                errors.append(["missing", target])
            elif hashes[target] != expected.lower():
                errors.append(["mismatch", target])
            covered.add(target)
    except (ValueError, KeyError, TypeError, RecursionError):
        errors.append(["invalid_manifest", name])
    if not covered:
        errors.append(["empty_manifest", name])
    unlisted = len(set(hashes) - covered - {name})
    return {"listed": len(covered), "unlisted": unlisted, "errors": errors}


def compare(hashes, sources):
    prefix = ""
    for marker, directory in (
        ("ais_rd_specification.md", "research/r1/reference/"),
        ("adaptive_reference.py", "research/r2/reference/"),
        ("R4-MCP.md", "research/v2/reference/"),
        ("native_scan.py", "research/t65/"),
    ):
        if marker in hashes:
            prefix = directory
            break
    if not prefix and not any(
        key.startswith(("backend/", "tests/", "integrations/", "research/", "sdk/"))
        or key in ("AIS-HANDOFF.md", "pyproject.toml")
        for key in hashes
    ):
        # Un README isolé dans un prototype ne représente pas le README du dépôt.
        return {"same": 0, "changed": [], "unmapped": len(hashes)}
    hashes = {prefix + key: value for key, value in hashes.items()}
    matches = sorted(hashes.keys() & sources.keys())
    return {
        "prefix": prefix,
        "source_snapshot": digest(json.dumps([(k, sources[k]) for k in matches]).encode()),
        "same": sum(hashes[key] == sources[key] for key in matches),
        "changed": [key for key in matches if hashes[key] != sources[key]],
        "unmapped": len(hashes) - len(matches),
    }


def operations(blob):
    schema = json.loads(blob)
    return {
        f"{method.upper()} {path}": spec
        for path, path_item in schema["paths"].items()
        for method, spec in path_item.items()
        if method in {"get", "put", "post", "patch", "delete", "head", "options", "trace"}
    }


def inspect_zip(blob, sources, depth=0, budget=None, annexes=None, current=None):
    """Lecture CRC par zipfile, profondeur et volume décompressé cumulés par lot."""
    if budget is None:
        budget = [128 << 20]
    result = {"sha256": digest(blob), "crc": "unchecked"}
    try:
        if depth > 3 or len(blob) > LIMIT:
            raise ValueError("limit")
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            infos = archive.infolist()
            budget[0] -= sum(x.file_size for x in infos)
            if budget[0] < 0 or len(infos) > 5000 or any(x.file_size > LIMIT for x in infos):
                raise ValueError("limit")
            files = {}
            seen = set()
            for entry in infos:
                name = entry.filename.removesuffix("/")
                if (
                    not safe_name(name)
                    or name.casefold() in seen
                    or entry.orig_filename != entry.filename
                    or stat.S_ISLNK(entry.external_attr >> 16)
                ):
                    raise ValueError("unsafe_or_duplicate_name")
                seen.add(name.casefold())
                data = archive.read(entry)
                if len(data) != entry.file_size or (entry.is_dir() and data):
                    raise ValueError("size")
                if not entry.is_dir():
                    files[name] = data
    except (zipfile.BadZipFile, RuntimeError, EOFError, OSError, zlib.error, ValueError) as exc:
        result["error"] = str(exc) if type(exc) is ValueError else type(exc).__name__
        return result
    hashes = {key: digest(value) for key, value in files.items()}
    manifests = {
        path: manifest(path, data, hashes)
        for path, data in sorted(files.items())
        if MANIFEST.fullmatch(path.split("/")[-1])
    }
    named = [key for key in hashes if re.fullmatch(r"[a-f0-9]{64}\.txt", key)]
    if named:
        manifests["<hash-names>"] = {
            "listed": len(named),
            "unlisted": len(files) - len(named),
            "errors": [["mismatch", key] for key in named if hashes[key] != key[:64]],
        }
    nested = {
        key: inspect_zip(data, sources, depth + 1, budget, annexes, current)
        for key, data in sorted(files.items())
        if key.lower().endswith(".zip")
    }
    if annexes:
        for key, value in hashes.items():
            filename = "downloads/" + key.split("/")[-1]
            if filename in annexes:
                result.setdefault("annex_matches", {})[key] = value == annexes[filename]
    if current is not None:
        for path, value in files.items():
            if path.split("/")[-1].lower() in ("openapi.json", "openapi.preview.json"):
                reports = result.setdefault("openapi", {})
                try:
                    old = operations(value)
                except (KeyError, ValueError, TypeError, RecursionError, AttributeError):
                    reports[path] = {"error": "invalid_openapi"}
                    continue
                shared = old.keys() & current.keys()
                reports[path] = {
                    "shared": len(shared),
                    "absent_today": sorted(old.keys() - current.keys()),
                    "changed_inline": sorted(key for key in shared if old[key] != current[key]),
                }
    result.update(
        crc="ok",
        files=len(files),
        manifests=manifests,
        nested=nested,
        complete=any(not m["errors"] and not m["unlisted"] for m in manifests.values()),
        sources=compare(hashes, sources),
    )
    return result


def inventory(downloads):
    names = (
        subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT)
        .decode("utf-8")
        .split("\0")
    )
    sources = {}
    for name in sorted(set(names)):
        file = ROOT / name
        if (
            safe_name(name)
            and file.is_file()
            and not file.is_symlink()
            and file.resolve().is_relative_to(ROOT)
            and file.stat().st_size <= LIMIT
        ):
            sources[name] = digest(file.read_bytes())
    selected = {
        "downloads/" + file.name: file
        for file in downloads.iterdir()
        if DOWNLOAD.fullmatch(file.name)
    }
    for file in [*ROOT.glob("AIS*.zip"), *(ROOT / "research").rglob("*.zip")]:
        selected[file.relative_to(ROOT).as_posix()] = file
    archives = {}
    annexes = {}
    schema = (ROOT / "schemas/openapi.json").read_bytes()
    current = operations(schema)
    for path, file in sorted(
        selected.items(), key=lambda item: (item[1].suffix.lower() == ".zip", item[0])
    ):
        if file.is_symlink() or not file.is_file() or file.stat().st_size > LIMIT:
            raise ValueError(f"Fichier non admissible : {path}")
        data = file.read_bytes()
        if file.suffix.lower() == ".zip":
            archives[path] = inspect_zip(data, sources, annexes=annexes, current=current)
        else:
            annexes[path] = digest(data)
    return {"openapi_sha256": digest(schema), "archives": archives, "annexes": annexes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("downloads", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    report = json.dumps(inventory(args.downloads), indent=2, ensure_ascii=False) + "\n"
    if args.write:
        output = ROOT / "research/program/archives.json"
        output.parent.mkdir(exist_ok=True)
        output.write_text(report, encoding="utf-8", newline="\n")
    else:
        print(report, end="")
