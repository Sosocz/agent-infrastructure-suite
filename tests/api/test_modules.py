from uuid import uuid4

import pytest

DIGEST = "a" * 64


def test_failure_bank(api):
    case = {
        "task": "PDF scanné",
        "environment": "linux",
        "model": "small",
        "method": "text",
        "cause": "empty",
    }
    key = api("POST", "failures", case)["id"]
    api("POST", "failures", case | {"environment": "windows"})
    query = {"query": "PDF", "environment": "linux"}
    assert api("POST", "failures/search", query) == []
    path = f"failures/{key}/resolution"
    body = {"method": "ocr", "sha256": DIGEST}
    api("POST", path, body, role="agent", code=403)
    api("POST", path, body, role="observer")
    api("POST", path, body, role="observer", code=409)
    assert [r["id"] for r in api("POST", "failures/search", query, role="reader")] == [key]
    assert api("GET", "failures/statistics")["risk"]["mean"] is None
    assert api("GET", "failures/statistics?environment=linux&successes=9")["risk"]["sample"] == 10
    assert api("POST", "failures/search", query, tenant=uuid4().hex) == []


def test_dataset_passport(api):
    original = {"content_b64": "YWJj"}
    req = original | {"source": "lab", "license": "MIT", "personal_data": False}
    key = api("POST", "datasets/register", req)["id"]
    root = f"datasets/{key}"
    assert api("POST", root + "/verify", original)["matches"]
    assert not api("POST", root + "/verify", {"content_b64": "YWJk"})["matches"]
    api("POST", root + "/versions", {"content_b64": "YWJk", "transformation": "normalize"})
    assert not api("POST", root + "/verify", original)["matches"]
    assert api("POST", root + "/verify", original | {"version": 1})["matches"]
    lineage = api("GET", root + "/lineage")
    assert len(lineage) == 2 and lineage[1]["parent"] == lineage[0]["fingerprint"]["sha256"]
    assert "content_b64" not in str(api("GET", root + "/passport"))
    api("POST", root + "/verify", {"content_b64": "!!"}, code=422)
    api("GET", root + "/passport", tenant=uuid4().hex, code=404)


def test_portable_state(api):
    spec = {
        "goal": "convert",
        "dependencies": {"one": [], "two": ["one"]},
        "completed": ["one"],
        "artifacts": {"one": DIGEST},
        "constraints": ["offline"],
    }
    item = api("POST", "transfers/export", spec)
    assert item["plan"]["remaining"] == ["two"]
    assert api("POST", "transfers/validate", item["manifest"])["ready"] == ["two"]
    imported = api("POST", "transfers/import", item["manifest"])
    assert imported["id"] != item["id"]
    assert api("GET", "transfers/" + imported["id"])["manifest"] == item["manifest"]
    for change in ({"permissions": ["all"]}, {"dependencies": {"one": ["one"]}}, {"artifacts": {}}):
        api("POST", "transfers/import", spec | change, code=422)


def test_vault(api):
    spec = {
        "hypothesis": "stable",
        "code_sha256": DIGEST,
        "image_sha256": DIGEST,
        "model": "v1",
        "dataset_sha256": DIGEST,
        "seed": 5,
        "abs_tol": 0.001,
    }
    job = api("POST", "experiments", spec)["id"]
    root = f"experiments/{job}"
    assert api("GET", root + "/compare")["status"] == "insufficient_data"
    api("POST", root + "/artifacts", {"name": "plot", "sha256": DIGEST})
    assert api("GET", root + "/manifest")["artifacts"]["plot"] == DIGEST
    for series, values in (("reference", [1, 2]), ("observed", [1.0001, 2.1])):
        api("POST", root + "/metrics", {"series": series, "values": values})
    assert api("GET", root + "/compare")["mismatches"] == [1]
    api("POST", root + "/metrics", {"series": "observed", "values": [1, 2]}, code=409)


def test_expiration(api):
    spec = {"source": "price-list", "version": "v1", "ttl_seconds": 60}
    key = api("POST", "knowledge", spec)["id"]
    path = f"knowledge/{key}"
    assert api("GET", path + "/status")["usable"]
    assert api("GET", path + "/status?source_version=v2")["status"] == "revalidate"
    api("POST", path + "/refresh", {"version": "v2"})
    assert api("GET", path + "/status?source_version=v2")["usable"]
    api("POST", path + "/invalidate")
    assert api("GET", path + "/status")["status"] == "invalidated"
    assert key in [r["id"] for r in api("GET", "knowledge/expired")]
    api("POST", path + "/refresh", {"version": "v3"}, role="reader", code=403)


@pytest.mark.parametrize(
    "route",
    [
        "datasets/id/passport",
        "failures/statistics",
        "knowledge/expired",
        "experiments/id/manifest",
        "transfers/id",
    ],
)
def test_products_are_independent(api, route):
    api("GET", route, modules=("coverage",), code=403)
    api("GET", "jobs", modules=(route.split("/")[0],), code=403)
