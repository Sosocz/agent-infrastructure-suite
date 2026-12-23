import io
import json
import zipfile
from hashlib import sha256

import pytest

from scripts.ais_archives import inspect_zip


def archive(**files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as stream:
        for name, value in files.items():
            stream.writestr(name, value)
    return buffer.getvalue()


HASH = sha256(b"ok").hexdigest()


def test_nested_corrupt_data_and_invalid_member_are_not_silently_accepted():
    inner = archive(data="unique-content").replace(b"unique-content", b"modified-bytes")
    result = inspect_zip(archive(**{"inner.zip": inner}), {})
    assert result["crc"] == "ok"
    assert result["nested"]["inner.zip"]["error"] == "BadZipFile"
    assert result["nested"]["inner.zip"]["crc"] == "unchecked"
    assert inspect_zip(archive(x="ok"), {}, budget=[1])["error"] == "limit"


@pytest.mark.parametrize("name", ["../x", "a//b", "/x", "C:/x", "A", "a.", "a\\b"])
def test_refuse_ambiguous_names(name):
    # ZipFile normalise les antislashs à l'écriture sous Windows.
    blob = archive(**{"a": "x", "z" * len(name): "y"}).replace(b"z" * len(name), name.encode())
    assert inspect_zip(blob, {})["error"] == "unsafe_or_duplicate_name"


def test_full_coverage_does_not_hide_historical_disagreement():
    stale = f"{HASH}  data\n"
    outer = f"{sha256(b'new').hexdigest()}  sub/data\n{sha256(stale.encode()).hexdigest()}  sub/SHA256SUMS\n"
    info = inspect_zip(
        archive(**{"sub/data": "new", "sub/SHA256SUMS": stale, "MANIFEST.sha256": outer}), {}
    )
    assert info["complete"]
    assert info["manifests"]["sub/SHA256SUMS"]["errors"] == [["mismatch", "sub/data"]]


@pytest.mark.parametrize(
    "manifest",
    [
        "",
        f"{HASH}  data\n{HASH}  data",
        f"{HASH}  missing",
        f"{HASH}  ../data",
        "bad",
    ],
)
def test_manifest_must_be_unambiguous_and_nonempty(manifest):
    info = inspect_zip(archive(data="ok", SHA256SUMS=manifest), {})
    assert not info["complete"]
    assert info["manifests"]["SHA256SUMS"]["errors"]


def test_json_and_sources_are_independent():
    manifest = json.dumps({"files": [{"path": "backend/foo", "sha256": HASH}]})
    info = inspect_zip(
        archive(**{"backend/foo": "ok", "MANIFEST.json": manifest, "extra.md": "ok"}),
        {"backend/foo": "new"},
        annexes={"downloads/extra.md": HASH},
    )
    assert not info["complete"]
    assert info["manifests"]["MANIFEST.json"]["unlisted"] == 1
    assert info["sources"]["changed"] == ["backend/foo"]
    assert info["annex_matches"] == {"extra.md": True}


def test_openapi_compares_methods_and_inline_contracts():
    old = json.dumps({"paths": {"/x": {"get": {}, "post": {}, "parameters": []}}})
    info = inspect_zip(archive(**{"openapi.json": old}), {}, current={"GET /x": {"new": 1}})
    assert info["openapi"]["openapi.json"] == {
        "shared": 1,
        "absent_today": ["POST /x"],
        "changed_inline": ["GET /x"],
    }
