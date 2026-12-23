"""Independent check of the T75 concept matrix: every claim points at existing evidence."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = json.loads((ROOT / "research/program/concepts-t75.json").read_text(encoding="utf-8"))


def test_every_concept_has_an_honest_record():
    concepts = MATRIX["concepts"]
    ids = [c["id"] for c in concepts]
    assert ids == [f"{i:02}" for i in range(1, 23)] + ["pulse"]
    for c in concepts:
        assert c["status"] in MATRIX["statuses"], c["id"]
        assert c["counterexample"] and c["missing"] and c["artefact"], c["id"]
        if c["status"] == "rejected":
            assert c.get("reason"), c["id"]
        if c["status"] == "delivered":
            # A delivered concept must name a T75 or existing test and, unless it is a pure
            # engine, a comparison or an explicit scope.
            assert c["test"].startswith("tests/"), c["id"]
            assert c.get("comparison") or c.get("scope") or c["id"] == "02", c["id"]


def test_referenced_tests_exist():
    for c in MATRIX["concepts"]:
        for ref in c["test"].replace(",", " ").split():
            if ref.startswith(("tests/", "scripts/")):
                path = ROOT / ref.split("::")[0]
                assert path.is_file(), (c["id"], ref)
                name = ref.partition("::")[2]
                if name:
                    assert ("def " + name) in path.read_text(encoding="utf-8"), (c["id"], ref)
