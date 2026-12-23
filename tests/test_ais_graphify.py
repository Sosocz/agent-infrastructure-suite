import pytest

from scripts import ais_graphify as index


@pytest.mark.parametrize(
    "source",
    [
        "apps/test.ts",
        "../other.py",
        "backend/../.local/x.py",
        "C:/tmp/file",
        "./apps/x",
        "/tmp/x",
        ".LOCAL/a",
    ],
)
def test_shared_map_scope(source):
    with pytest.raises(ValueError):
        index.validate({"nodes": [{"source_file": source}], "links": [{}]})


def test_refresh_is_local(tmp_path, monkeypatch):
    monkeypatch.setattr(index, "ROOT", tmp_path)
    monkeypatch.setattr(index, "OUT", tmp_path / "graphify-out")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    (tmp_path / ".graphifyignore").write_text("*.zip\n")
    (tmp_path / ".gitignore").write_text(".local/\n")
    calls = []

    def record(args, **kw):
        assert "OPENAI_API_KEY" not in kw["env"]
        calls.append(args[1:])

    monkeypatch.setattr(index.subprocess, "run", record)
    with pytest.raises(ValueError):
        index.refresh()
    assert not calls
    (tmp_path / ".graphifyignore").write_text("*.zip\napps/\n")
    index.OUT.mkdir()
    (index.OUT / "graph.json").write_text(
        '{"nodes":[{"source_file":"backend/test.py"}],"links":[{}]}'
    )
    assert index.refresh() == (1, 1)
    assert calls == [["extract", ".", "--code-only"], ["cluster-only", ".", "--no-viz"]]
