from hashlib import sha256


def test_transfer_verifies_required_bytes_only(api):
    spec = {
        "goal": "convert",
        "dependencies": {"one": [], "two": ["one"]},
        "completed": ["one"],
        "artifacts": {"one": sha256(b"abc").hexdigest()},
    }
    exported = api("POST", "transfers/export", spec)
    assert exported["reusable"] == []
    assert sha256(exported["canonical_json"].encode()).hexdigest() == exported["manifest_sha256"]
    assert (
        api("POST", "transfers/export", dict(reversed(list(spec.items()))))["canonical_json"]
        == exported["canonical_json"]
    )
    api("POST", "transfers/import", spec | {"content_b64": {"one": "YWJk"}}, code=422)
    verified = api("POST", "transfers/import", spec | {"content_b64": {"one": "YWJj"}})
    assert verified["reusable"] == ["one"]
    assert verified["manifest_sha256"] == exported["manifest_sha256"]
    assert "content_b64" not in str(api("GET", "transfers/" + verified["id"]))


def test_compatibility_keys_and_declarations(api):
    case = {
        "task": "PDF",
        "method": "scan",
        "environment": {"ocr": "v5", "os": "linux"},
        "cause": "empty",
        "model": "small",
    }
    key = api("POST", "failures", case)["id"]
    api(
        "POST", f"failures/{key}/resolution", {"method": "ocr", "sha256": "e" * 64}, role="observer"
    )
    query = {"query": "pdf", "method": "scan", "environment": {"ocr": "v5", "os": "other"}}
    assert api("POST", "failures/search", query) == []
    api("POST", "failures/compatibility", {"method": "scan", "keys": ["ocr"]})
    assert api("POST", "failures/search", query)[0]["id"] == key
    for bad in [{"os": "linux"}, {"ocr": "v4"}]:
        assert api("POST", "failures/search", query | {"environment": bad}) == []
    result = api("GET", "failures/statistics")
    assert result["failure_risk"]["wilson_95"] is None and result["cause_frequency"] == {"empty": 1}
    api(
        "POST",
        "datasets/register",
        {"source": "lab", "content_b64": "YWJj", "license": "any text", "personal_data": False},
        code=422,
    )
