import json
import os
import subprocess
import sys
from hashlib import sha256
from zipfile import ZipFile

import pytest

from scripts.distribution import extra, write


@pytest.mark.parametrize("kind", ["client", "server"])
def test_clean_reproducible_archives(kind, tmp_path):
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    assert write(kind, a) == write(kind, b)
    with ZipFile(a) as z:
        names = set(z.namelist())
        assert ("docker-compose.yml" in names) == (kind == "server")
        if kind == "server":
            assert b"dashboard" not in z.read("docker-compose.yml")
            assert b"/usr/share/doc/ais" in z.read("Dockerfile")
            assert b"third-party-licenses/NOTICES.txt" in z.read(".dockerignore")
        components = json.loads(z.read("third-party-licenses/sbom.cdx.json"))["components"]
        refs = {c["bom-ref"] for c in components}
        assert {ref.split("@")[0] for ref in refs if ref.startswith("npm:")} == (
            {"npm:typescript"} if kind == "client" else set()
        )
        assert any(c["name"] == "ortools" for c in components) == (kind == "server")
        notices = z.read("third-party-licenses/NOTICES.txt").decode()
        assert all(f"===== {ref} | " in notices for ref in refs)
        assert "No local notice text" not in notices
        assert not any(
            n.startswith(("apps/", ".local/", ".venv/"))
            or "node_modules/" in n
            or n.endswith((".key", ".pem", ".db", ".pyc"))
            for n in names
        )
        assert ("backend/main.py" in names) == (kind == "server")
        assert ("integrations/verify/criteria.py" in names) == (kind == "client")
        expected = {n: sha256(z.read(n)).hexdigest() for n in names - {"SHA256SUMS"}}
        assert {
            line[66:]: line[:64] for line in z.read("SHA256SUMS").decode().splitlines()
        } == expected
    with pytest.raises(ValueError):
        extra(tmp_path, ".local/team-url")
    with pytest.raises(FileExistsError):
        write(kind, a)


def test_server_archive_contains_importable_local_contracts(tmp_path):
    package = tmp_path / "server.zip"
    write("server", package)
    folder = tmp_path / "extracted"
    with ZipFile(package) as archive:
        for name in archive.namelist():
            target = folder / name
            assert target.resolve().is_relative_to(folder.resolve())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(name))
    source = """
from pathlib import Path
from backend import qualification
from integrations.verify import cooperative, recovery
for module in (qualification, cooperative, recovery):
    assert Path(module.__file__).resolve().is_relative_to(Path.cwd())
print('local contracts imported from extracted server')
"""
    subprocess.run(
        [sys.executable, "-c", source],
        cwd=folder,
        env=dict(os.environ, PYTHONPATH=str(folder)),
        check=True,
        timeout=30,
        capture_output=True,
        text=True,
    )
