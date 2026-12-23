import sqlite3

import pytest

from backend.engines.preview import Preview, preview_action


def model():
    return {
        "resources": {
            k: {"version": "v1", "cost_micros": 5, "parents": p}
            for k, p in {
                "catalog": [],
                "price": ["catalog"],
                "cart": ["price"],
                "other": [],
            }.items()
        },
        "budget_micros": 10,
        "authorized": ["catalog", "price"],
        "alternatives": {
            "both": {k: {"expected": "v1", "replacement": "v2"} for k in ["price", "catalog"]}
        },
        "scenarios": {
            "race": {"versions": {"catalog": "v3"}},
            "lost": {"unavailable": ["catalog"]},
            "revoke": {"revoked": ["price"]},
            "partial": {"fail_before": "price"},
        },
    }


def test_preview_matches_independent_sql_execution():
    spec = Preview.model_validate(model())
    result = preview_action(spec)
    assert not result["can_execute"]
    cases = result["alternatives"]["both"]
    for name in cases:
        db = sqlite3.connect(":memory:")
        try:
            db.execute("create table resources(name text primary key, version text)")
            db.executemany("insert into resources values (?, 'v1')", [(k,) for k in spec.resources])
            if name == "race":
                db.execute("update resources set version='v3' where name='catalog'")
            if name not in ("lost", "revoke"):
                for k in ["catalog", "price"]:
                    if k == "price" and name == "partial":
                        break
                    if not db.execute(
                        "update resources set version='v2' where name=? and version='v1'", (k,)
                    ).rowcount:
                        break
            assert cases[name]["predicted_versions"] == dict(
                db.execute("select * from resources where version='v2'")
            )
        finally:
            db.close()
    assert cases["nominal"]["sequence"] == ["catalog", "price"]
    assert cases["nominal"]["recheck"] == ["cart"]
    assert cases["partial"]["recheck"] == ["cart", "price"]
    assert cases["partial"]["applied_micros"] == 5
    assert cases["race"]["stale_dependencies"] == ["catalog", "price"]
    assert cases["lost"]["unavailable"] == ["catalog", "price"]
    assert cases["revoke"]["denied"] == ["price"]
    assert spec == Preview.model_validate(model())


def test_alternatives_and_scope():
    data = model()
    data["budget_micros"] = 5
    data["alternatives"]["one"] = {"price": data["alternatives"]["both"]["price"]}
    rows = preview_action(Preview.model_validate(data))["alternatives"]
    assert rows["both"]["nominal"]["over_budget"]
    assert rows["one"]["nominal"]["state"] == "simulated"
    assert rows["one"]["race"]["state"] == "blocked"


def test_last_target_stale_prevents_first_write():
    data = model()
    data["scenarios"]["late"] = {"versions": {"price": "v2"}}
    report = preview_action(Preview.model_validate(data))["alternatives"]["both"]["late"]
    db = sqlite3.connect(":memory:")
    try:
        db.execute("create table r(id text primary key, version text)")
        db.executemany("insert into r values (?,?)", [("catalog", "v1"), ("price", "v2")])
        before = dict(db.execute("select * from r"))
        with db:
            if all(before[k] == c["expected"] for k, c in data["alternatives"]["both"].items()):
                db.execute("update r set version='v2'")
        assert dict(db.execute("select * from r")) == before
        assert report["state"] == "blocked" and report["sequence"] == []
    finally:
        db.close()


def test_cached_impact_matches_transfer():
    from itertools import combinations

    from backend.engines.preview import Impact
    from backend.engines.transfers import descendants

    impact = Impact(Preview.model_validate(model()))
    for n in range(5):
        for roots in combinations(impact.graph, n):
            assert impact.affected(roots) == descendants(impact.graph, roots)


@pytest.mark.parametrize("bad", ["cycle", "unknown", "cost", "role", "nominal"])
def test_invalid(bad):
    data = model()
    if bad == "cycle":
        data["resources"]["catalog"]["parents"] = ["cart"]
    elif bad == "unknown":
        data["scenarios"]["race"]["unavailable"] = ["missing"]
    elif bad == "cost":
        data["budget_micros"] = True
    elif bad == "role":
        data["authorized"] = ["catalog", "catalog"]
    else:
        data["scenarios"]["nominal"] = {}
    with pytest.raises(ValueError):
        Preview.model_validate(data)
