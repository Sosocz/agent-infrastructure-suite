"""List routes of the five secondary products: pagination, summaries, tenant isolation, roles."""

from uuid import uuid4

DIGEST = "a" * 64
CREATE = {
    "failures": (
        "failures",
        {"task": "pdf", "environment": "linux", "model": "m", "method": "ocr", "cause": "empty"},
    ),
    "datasets": (
        "datasets/register",
        {"content_b64": "YWJj", "source": "lab", "license": "MIT", "personal_data": False},
    ),
    "transfers": (
        "transfers/export",
        {"goal": "convert", "dependencies": {"one": []}, "completed": [], "artifacts": {}},
    ),
    "experiments": (
        "experiments",
        {
            "hypothesis": "stable",
            "code_sha256": DIGEST,
            "image_sha256": DIGEST,
            "model": "v1",
            "dataset_sha256": DIGEST,
            "seed": 5,
        },
    ),
    "knowledge": ("knowledge", {"source": "lab", "version": "v1", "ttl_seconds": 60}),
}


def test_lists_are_paginated_isolated_and_compact(api):
    for product, (path, body) in CREATE.items():
        ids = [api("POST", path, body)["id"] for _ in range(3)]
        first = api("GET", f"{product}?limit=2", role="reader")
        rest = api("GET", f"{product}?limit=2&offset=2", role="reader")
        assert [e["id"] for e in first["items"] + rest["items"]] == ids[::-1], product
        assert first["has_more"] and not rest["has_more"]
        assert all(
            type(v) in (str, int, bool) or v is None
            for e in first["items"]
            for v in e["summary"].values()
        )
        assert "canonical_json" not in first["items"][0]["summary"]
        assert api("GET", product, tenant=uuid4().hex)["items"] == []
        api("GET", product, role="agent", code=403)
        api("GET", f"{product}?limit=101", code=422)


def test_jobs_offset_respects_postgresql_bigint(api):
    assert api("GET", "jobs?limit=1&offset=9223372036854775807") == []
    api("GET", "jobs?limit=1&offset=9223372036854775808", code=422)
