"""Offline CycloneDX inventory of the two lockfiles and locally installed notices."""

import json
import re
import tomllib
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "third-party-licenses"


def checked_version(name, locked, installed):
    if locked != installed:
        raise ValueError(f"{name}: locked {locked}, installed {installed}")
    return installed


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def license_text(files):
    return [
        p.read_text(encoding="utf-8", errors="replace").strip()
        for p in sorted(files)
        if p.is_file()
        and (
            ".dist-info/licenses/" in p.as_posix()
            or re.search(r"licen[cs]e|notice|copying", p.name, re.IGNORECASE)
        )
    ]


def declared_licenses(meta, directory):
    """PEP 639 paths are relative to the installed .dist-info/licenses directory."""
    version = tuple(int(v) for v in meta["Metadata-Version"].split("."))
    if version < (2, 4):
        return set()
    return {f"{directory}/licenses/{name}" for name in meta.get_all("License-File", [])}


def python_info(name, version):
    if (name, version) == ("httpx2-jsfetch", "1.0"):
        # Emscripten-only wheel. Its license was extracted after checking the uv.lock SHA-256.
        data = (OUT / "supplement/httpx2-jsfetch-1.0.txt").read_bytes()
        if (
            sha256(data).hexdigest()
            != "7e7d6dbaf7fe160d39fd6e84fd02c33cab96bcbea34d36998d545bceb4a19c30"
        ):
            raise ValueError("Supplement differs from verified wheel")
        return "BSD-3-Clause", [data.decode()], "verified-wheel"
    try:
        dist = distribution(name)
    except PackageNotFoundError:
        if (name, version) == ("colorama", "0.4.6"):
            return "BSD-3-Clause", [], "platform-conditional"
        raise
    checked_version(name, version, dist.version)
    meta = dist.metadata
    expression = meta.get("License-Expression") or meta.get("License")
    if (name, version) == ("colorama", "0.4.6"):
        expression = "BSD-3-Clause"
    if name == "ortools" and expression == "Apache 2.0":
        expression = "Apache-2.0"
    files = {str(f): Path(dist.locate_file(f)) for f in dist.files or [] if ".dist-info/" in str(f)}
    (directory,) = [p.rsplit("/", 1)[0] for p in files if p.endswith(".dist-info/METADATA")]
    for path in sorted(declared_licenses(meta, directory)):
        if path not in files or not files[path].is_file():
            raise ValueError(f"Missing declared license file: {path}")
    texts = license_text(files.values())
    return expression, texts, "installed"


def npm_notices(path, name, version):
    texts = license_text(path.glob("*"))
    if name == "next":
        # Bundled third parties do not have their own lockfile rows.
        compiled = path / "dist" / "compiled"
        for notice in sorted(compiled.rglob("*"), key=lambda p: p.as_posix()):
            if not re.fullmatch(
                r"(licen[cs]e|notice|copying)(\.[a-z]+)?", notice.name, re.IGNORECASE
            ):
                continue
            if not notice.is_file() or not notice.resolve().is_relative_to(path):
                continue
            label = name + "/" + notice.relative_to(path).as_posix()
            text = notice.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                texts.append(f"Bundled notice: {label}\n{text}")
    if name in {"client-only", "server-only"} and version == "0.0.1" and not texts:
        # Both React marker packages ship without a standalone notice.
        react = ROOT / "node_modules" / "react" / "LICENSE"
        if react.is_file() and react.resolve().is_relative_to(ROOT):
            texts.append(
                f"Upstream React notice for {name}@{version} "
                "(supplement from installed react/LICENSE)\n"
                + react.read_text(encoding="utf-8").strip()
            )
    return texts


def inventory():
    components = {}
    notices = {}

    def add(kind, name, version, expression, texts, source):
        ref = f"{kind}:{name}@{version}"
        if not expression or expression in {"UNKNOWN", "NOASSERTION"} or "\n" in expression:
            raise ValueError(f"License review required for {ref}")
        row = {
            "type": "library",
            "bom-ref": ref,
            "name": name,
            "version": version,
            "licenses": [{"expression": expression}],
            "properties": [
                {"name": "ais:license-source", "value": source},
                {"name": "ais:notice-files", "value": str(len(texts))},
            ],
        }
        if ref in components:
            if row["licenses"] != components[ref]["licenses"]:
                raise ValueError("Conflicting license declarations for " + ref)
            if not texts:
                return
        components[ref] = row
        notices[ref] = texts

    for dep in tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]:
        if "registry" in dep["source"]:
            name, version = dep["name"], dep["version"]
            add("pypi", name, version, *python_info(name, version))
    for key, dep in read_json(ROOT / "package-lock.json")["packages"].items():
        if "node_modules/" not in key or dep.get("link"):
            continue
        name = key.rsplit("node_modules/", 1)[1]
        path = (ROOT / key).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError("Unexpected dependency path")
        installed = path / "package.json"
        if installed.exists():
            meta = read_json(installed)
            checked_version(name, dep["version"], meta["version"])
            if meta["name"] != name or meta.get("license") != dep.get("license"):
                raise ValueError(f"Metadata differs from lockfile for {name}")
        add(
            "npm",
            name,
            dep["version"],
            dep.get("license"),
            npm_notices(path, name, dep["version"]),
            "installed" if installed.exists() else "lockfile-only",
        )
    refs = sorted(components)
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "components": [components[ref] for ref in refs],
    }
    sections = [
        "Scope: locked PyPI and npm packages. Only locally available license texts are included.",
        "Absent platform variants require review before distributing that build.",
    ]
    for ref in refs:
        expression = components[ref]["licenses"][0]["expression"]
        sections.append(f"===== {ref} | {expression} =====")
        sections.extend(
            notices[ref] or ["No local notice text. Review upstream before distribution."]
        )
    return sbom, "\n\n".join(sections) + "\n"


if __name__ == "__main__":
    sbom, notices = inventory()
    OUT.mkdir(exist_ok=True)
    (OUT / "sbom.cdx.json").write_text(
        json.dumps(sbom, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    (OUT / "NOTICES.txt").write_text(notices, encoding="utf-8", newline="\n")
    print(len(sbom["components"]), "components")
