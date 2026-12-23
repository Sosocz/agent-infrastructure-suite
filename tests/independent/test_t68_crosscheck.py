"""T68 virtual image fixtures. No local Docker images required for these tests."""

import tarfile
from io import BytesIO

import pytest

from research.validation.t68 import digest
from research.validation.t68_crosscheck import apply_layer, dynamic, resolve, save


def layer(entries):
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for path, data in entries:
            entry = tarfile.TarInfo(path)
            if isinstance(data, tuple):
                entry.type, entry.linkname = data
                archive.addfile(entry)
            else:
                entry.size = len(data)
                archive.addfile(entry, BytesIO(data))
    stream.seek(0)
    return stream


def test_virtual_whiteouts_and_link_resolution():
    image = {}
    apply_layer(
        image,
        layer(
            [
                ("old/a", b"lower"),
                ("old/b", b"gone"),
                ("old2/c", b"preserve"),
                ("gone/x", b"gone"),
                ("usr/lib/sample.so.1.2", b"fixture"),
                ("usr/lib/alias", (tarfile.SYMTYPE, "sample.so.1.2")),
                ("lib", (tarfile.SYMTYPE, "/usr/lib")),
                ("libx", (tarfile.LNKTYPE, "usr/lib/sample.so.1.2")),
                ("a", (tarfile.SYMTYPE, "b")),
                ("b", (tarfile.SYMTYPE, "a")),
                ("lost", (tarfile.SYMTYPE, "absent")),
            ]
        ),
    )
    apply_layer(image, layer([("old/a", b"upper"), ("old/.wh..wh..opq", b""), (".wh.gone", b"")]))
    assert image["old/a"]["sha256"] == digest(b"upper")
    assert "old/b" not in image and "gone/x" not in image and "old2/c" in image
    assert resolve(image, "lib/alias") == resolve(image, "libx") == "usr/lib/sample.so.1.2"
    assert resolve(image, "a") is resolve(image, "lost") is None
    with pytest.raises(ValueError, match="invalid archive entry"):
        apply_layer(image, layer([("../not-local", b"sample")]))


def test_name_ambiguity_missing_and_unsupported_paths_are_explicit():
    data = {"sha256": digest(b"fixture"), "needed": [], "soname": "demo.so.1"}
    view = {
        "a/demo.so.1.0": data,
        "a/demo.so.1": {"target": "demo.so.1.0", "symlink": True},
        "b/demo.so.1": data,
        "plugin.so": data | {"soname": None, "needed": ["demo.so.1", "missing.so"]},
        "bin/utility": data | {"soname": None, "needed": ["other.so"]},
    }
    inv = {
        "image": "fixture",
        "native_sha256": {k: data["sha256"] for k in ("a/demo.so.1.0", "b/demo.so.1", "plugin.so")},
        "notice_sha256": {},
    }
    report = dynamic(view, inv)
    assert report["multiple_candidates"] == ["demo.so.1"]
    assert report["without_named_elf"] == {"missing.so": ["plugin.so"]}
    assert report["extra_elf_sha256"] == {"bin/utility": data["sha256"]}
    assert report["extra_missing_names"] == ["other.so"]
    assert len(report["names"]["demo.so.1"]["declared"]) == 2
    inv["native_sha256"]["plugin.so"] = digest(b"different")
    with pytest.raises(ValueError, match="wrong native_sha256"):
        dynamic(view, inv)


def test_refuse_evidence_replacement(tmp_path):
    save("result.json", {"count": 1}, tmp_path)
    save("result.json", {"count": 1}, tmp_path)
    with pytest.raises(ValueError, match="existing evidence differs"):
        save("result.json", {"count": 2}, tmp_path)
