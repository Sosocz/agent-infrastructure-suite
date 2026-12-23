"""Preserve license files even when their names do not resemble LICENSE."""

from email.message import EmailMessage

import pytest

from scripts import inventory, target_inventory


def metadata():
    message = EmailMessage()
    message["Metadata-Version"] = "2.4"
    message["Name"] = "example"
    message["Version"] = "1.0"
    message["License-Expression"] = "MIT"
    for name in ("LICENSE", "components/HAVEN_MIT", "AUTHORS"):
        message["License-File"] = name
    return message


def sample(tmp_path, monkeypatch):
    folder = tmp_path / "example-1.0.dist-info"
    (folder / "licenses" / "components").mkdir(parents=True)
    (folder / "METADATA").write_bytes(metadata().as_bytes())
    for name in metadata().get_all("License-File"):
        (folder / "licenses" / name).write_text(name, encoding="utf-8")
    (folder / "unrelated.txt").write_text("private", encoding="utf-8")

    class Package:
        version = "1.0"
        locate_file = staticmethod(lambda p: tmp_path / p)

    pkg = Package()
    pkg.files = [p.relative_to(tmp_path).as_posix() for p in folder.rglob("*") if p.is_file()]
    pkg.metadata = metadata()
    monkeypatch.setattr(inventory, "distribution", lambda _: pkg)
    return folder


def test_source_includes_declared_files_only_inside_license_tree(tmp_path, monkeypatch):
    sample(tmp_path, monkeypatch)
    _, texts, _ = inventory.python_info("example", "1.0")
    assert set(texts) == {"LICENSE", "components/HAVEN_MIT", "AUTHORS"}


def test_missing_declared_file_stops_inventory(tmp_path, monkeypatch):
    sample(tmp_path, monkeypatch)
    inventory.distribution("example").metadata["License-File"] = "not-installed"
    with pytest.raises(ValueError, match="not-installed"):
        inventory.python_info("example", "1.0")


def test_image_recognizes_nested_names_without_matching_unrelated_files():
    prefix = "srv/.venv/lib/python3.13/site-packages/example-1.0.dist-info/"
    for name in metadata().get_all("License-File"):
        assert target_inventory.is_notice(prefix + "licenses/" + name)
    assert target_inventory.is_notice("usr/share/doc/example/copyright")
    assert target_inventory.is_notice("node_modules/example/LICENSE-MIT")
    assert not target_inventory.is_notice(prefix + "AUTHORS")
    assert not target_inventory.is_notice("app/licenses/config.json")
