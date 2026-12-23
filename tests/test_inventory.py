import json
import tomllib
from pathlib import Path


def test_inventory_accounts_for_every_locked_external_component():
    root = Path("third-party-licenses")
    assert (root / "sbom.cdx.json").is_file()
    sbom = json.loads((root / "sbom.cdx.json").read_text(encoding="utf-8"))
    identities = {item["bom-ref"] for item in sbom["components"]}
    uv = tomllib.loads(Path("uv.lock").read_text(encoding="utf-8"))
    for entry in uv["package"]:
        if "registry" in entry["source"]:
            assert f"pypi:{entry['name']}@{entry['version']}" in identities
    if Path("package-lock.json").exists():
        for key, row in json.loads(Path("package-lock.json").read_text())["packages"].items():
            if "node_modules/" in key and not row.get("link"):
                assert f"npm:{key.split('node_modules/')[-1]}@{row['version']}" in identities
    assert all(
        c["licenses"][0]["expression"] not in ("", "UNKNOWN", "NOASSERTION")
        for c in sbom["components"]
    )
    notices = (root / "NOTICES.txt").read_text(encoding="utf-8")
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in notices
    assert "Copyright" in notices and "SQLAlchemy".casefold() in notices.casefold()


def test_inventory_rejects_mismatching_package_versions():
    import pytest

    from scripts.inventory import checked_version

    with pytest.raises(ValueError):
        checked_version("abc", "1.0", "2.0")


def test_vendored_notices_are_preserved_with_relative_source_paths():
    notices = Path("third-party-licenses/NOTICES.txt").read_text(encoding="utf-8")
    assert "next/dist/compiled/@babel/runtime/LICENSE" in notices
    for package in ("client-only", "server-only"):
        assert f"{package}@0.0.1 | MIT" in notices
        assert f"Upstream React notice for {package}@0.0.1" in notices
