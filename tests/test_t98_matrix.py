"""The official matrix matches its generator and claims nothing without evidence."""

import json

from scripts import t98_matrix as m


def test_official_matrix_is_current_and_honest():
    data = m.build()
    saved = (m.ROOT / "research/program/matrix-t98.json").read_text(encoding="utf-8")
    assert json.loads(saved) == json.loads(json.dumps(data))
    assert (m.ROOT / "docs/MATRIX.md").read_text(encoding="utf-8") == m.page(data)
    assert [r["id"] for r in data["concepts"]] == [f"{n:02}" for n in range(1, 23)]
    for r in data["concepts"]:
        assert r["niveau"] <= 5 and r["limite"] and r["reste"] and r["origine"] in m.ORIGIN, r[
            "nom"
        ]
        assert all((m.ROOT / p).is_file() for p in r["preuves"]), r["nom"]
        assert r["niveau"] < 5 or r["preuves"][0].startswith(m.RESULTS), r["nom"]
        assert r["niveau"] < 4 or any("test_" in p for p in r["preuves"]), r["nom"]
