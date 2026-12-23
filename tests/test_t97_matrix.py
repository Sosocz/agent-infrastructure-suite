"""The published matrix matches its generator and never claims a level without its evidence."""

import json

from scripts import t97_matrix as m


def test_matrix_is_current_complete_and_backed_by_files():
    data = m.build()
    saved = (m.ROOT / "research/program/matrix-t97.json").read_text(encoding="utf-8")
    assert json.loads(saved) == json.loads(json.dumps(data))
    assert (m.ROOT / "docs/MATRIX-T97.md").read_text(encoding="utf-8") == m.page(data)
    assert [r["id"] for r in data["concepts"]] == [f"{n:02}" for n in range(1, 23)]
    assert [r["id"] for r in data["capacités"]] == list(range(1, 32))
    for row in data["concepts"] + data["capacités"]:
        assert row["niveau"] <= 5 and row["limite"] and row["reste"], row["nom"]
        assert all((m.ROOT / p).is_file() for p in row["preuves"]), row["nom"]
        if row["niveau"] >= 4:
            assert any("test_" in p or p.startswith("docs/") for p in row["preuves"]), row["nom"]
        if row["niveau"] >= 5:
            assert row["preuves"][0].startswith(m.RESULTS), row["nom"]
