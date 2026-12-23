"""Check selected Linux artifacts against both locks and exported image file hashes."""

import base64
import csv
import hashlib
import io
import json
import re
import tarfile
import tomllib
import urllib.request
from pathlib import Path
from zipfile import ZipFile

OUT = Path("dist/t64-inventories")


def fetch(url, origin):
    if not url.startswith(origin):
        raise ValueError("unexpected registry")
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def evidence(name):
    return json.loads((OUT / (name + ".evidence.json")).read_text())["native_sha256"]


def require(condition, path):
    if not condition:
        raise ValueError(path)


def wheels(commercial=False):
    packages = tomllib.loads(Path("uv.lock").read_text())["package"]
    results = {}
    images = {k: evidence(k) for k in ("base", "topology")}
    if commercial:
        topology_evidence = json.loads((OUT / "topology.evidence.json").read_text())
        links = topology_evidence["native_links"]
        require(
            links["srv/deps/ortools/.libs/libz.so.1"] == "/usr/lib/libz.so.1", "zlib substitution"
        )
        require(links["usr/lib/libz.so.1"] == "libz.so.1.4", "system zlib target")
        zlib_digest = images["topology"]["usr/lib/libz.so.1.4"]
    for package in packages:
        name = package["name"]
        if name not in ("numpy", "ortools", "pandas", "psycopg-binary"):
            continue
        (wheel,) = [
            w
            for w in package["wheels"]
            if "cp313-cp313-manylinux" in w["url"] and "x86_64" in w["url"]
        ]
        raw = fetch(wheel["url"], "https://files.pythonhosted.org/")
        require("sha256:" + hashlib.sha256(raw).hexdigest() == wheel["hash"], name)
        if commercial and name == "psycopg-binary":
            require(
                all(not any("psycopg_binary" in p for p in native) for native in images.values()),
                "obsolete binary driver still present",
            )
            results[name] = {
                "lock": wheel,
                "removed": True,
                "replacement": "psycopg-c 3.3.10 with system libpq-18",
            }
            continue
        targets = ["base", "topology"] if name == "psycopg-binary" else ["topology"]
        with ZipFile(io.BytesIO(raw)) as z:
            (record,) = [p for p in z.namelist() if p.endswith(".dist-info/RECORD")]
            rows = {p: d for p, d, _ in csv.reader(io.StringIO(z.read(record).decode()))}
            files = {}
            replacements = {}
            for path in z.namelist():
                if not re.search(r"\.so(?:\.\d+)*$", path):
                    continue
                digest = hashlib.sha256(z.read(path))
                require(
                    rows[path]
                    == "sha256=" + base64.urlsafe_b64encode(digest.digest()).decode().rstrip("="),
                    path,
                )
                if commercial and name == "ortools" and path == "ortools/.libs/libz.so.1":
                    replacements[path] = {
                        "original_wheel_sha256": digest.hexdigest(),
                        "system_path": "usr/lib/libz.so.1.4",
                        "system_sha256": zlib_digest,
                    }
                    continue
                for target in targets:
                    require(
                        any(
                            (k.endswith("/site-packages/" + path) or k == "srv/deps/" + path)
                            and v == digest.hexdigest()
                            for k, v in images[target].items()
                        ),
                        path,
                    )
                files[path] = digest.hexdigest()
            require(files, name)
            results[name] = {
                "lock": wheel,
                "targets": targets,
                "verified": files,
                "replacements": replacements,
                "license_paths": [
                    p for p in rows if re.search("license|notice|copying", p, re.IGNORECASE)
                ],
            }
            print(name, len(files), flush=True)
    require(len(results) == 4, "wheel count")
    return results


def portal():
    lock = json.loads(Path("package-lock.json").read_text())["packages"]
    actual = evidence("portal")
    results = {}
    for name in ("@img/sharp-libvips-linuxmusl-x64", "@img/sharp-linuxmusl-x64"):
        dep = lock["node_modules/" + name]
        data = fetch(dep["resolved"], "https://registry.npmjs.org/@img/")
        require(
            "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
            == dep["integrity"],
            name,
        )
        row = {
            "version": dep["version"],
            "integrity": dep["integrity"],
            "verified": {},
            "notices": [],
        }
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
            for f in t:
                if not f.isfile():
                    continue
                raw = t.extractfile(f).read()
                if f.name == "package/versions.json":
                    row["versions"] = json.loads(raw)
                if re.fullmatch(
                    "package/(LICENSE|NOTICE|COPYING)([.][a-z]+)?", f.name, re.IGNORECASE
                ):
                    target = OUT / (
                        name.split("/")[1]
                        + "-"
                        + dep["version"]
                        + "-"
                        + f.name.split("/")[1]
                        + ".txt"
                    )
                    target.write_bytes(raw)
                    row["notices"].append(target.name)
                if re.search(r"\.so(?:\.\d+)*$|\.node$", f.name):
                    path = "app/node_modules/" + name + "/" + f.name.removeprefix("package/")
                    require(actual[path] == hashlib.sha256(raw).hexdigest(), path)
                    row["verified"][path] = actual[path]
        require(row["verified"], name)
        results[name] = row
    return results


if __name__ == "__main__":
    data = {"portal": portal(), "wheels": wheels()}
    (OUT / "native.json").write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
