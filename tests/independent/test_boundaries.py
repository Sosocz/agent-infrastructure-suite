"""The proprietary server never reaches the client kit."""

from pathlib import Path

import pytest

from scripts.boundaries import CLASSES, PREFIXES, ROOT, imports, kind, tracked
from scripts.distribution import bundle

SERVER_ONLY = {"backend", "infrastructure", "scripts"}


def test_known_classes_and_live_prefixes():
    assert set(PREFIXES.values()) == set(CLASSES)
    if not (ROOT / ".git").exists():
        pytest.skip("not a Git checkout")
    names = tracked()
    assert [p for p in PREFIXES if not any(n.startswith(p) for n in names)] == []


def test_client_code_never_imports_the_server():
    files = [p for top in ("sdk", "integrations") for p in (ROOT / top).rglob("*.py")]
    files = [p for p in files if not {"node_modules", ".venv"} & set(p.parts)]
    client = [p for p in files if kind(p.relative_to(ROOT).as_posix()) == "client"]
    assert len(client) > 20
    bad = {p.name: hit for p in client if (hit := imports(p.read_text("utf-8")) & SERVER_ONLY)}
    assert bad == {}


def test_import_scan_sees_nested_imports():
    assert imports("def f():\n    from backend.core import x\n") == {"backend"}


def test_client_archive_holds_no_server_or_portal_file():
    names = set(bundle("client")) - {"SHA256SUMS", "sdk/typescript/package-lock.json"}
    assert {n: kind(n) for n in names if kind(n) not in {"client", "guide"}} == {}


def test_server_archive_holds_no_portal_or_internal_file():
    names = set(bundle("server")) - {"SHA256SUMS"}
    assert {n: kind(n) for n in names if kind(n) in {"portal", "internal"}} == {}
    assert any(Path(n).parts[0] == "backend" for n in names)
