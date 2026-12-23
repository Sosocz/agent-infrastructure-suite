"""T50. Exact arithmetic at the acceptance boundary of a precommitted plan."""

from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("jsonschema")
from integrations.verify.criteria import evaluate, prepare


@pytest.mark.parametrize(
    ("kind", "maximum", "rows"),
    [
        (
            "number",
            1,
            [("1.00000000000000001", False), ("1.0", True), ("0.99999999999999999", True)],
        ),
        ("number", 0, [("1e-5000", False), ("-1e-5000", True), ("-0", True)]),
        (
            "integer",
            3,
            [("3.00000000000000001", False), ("3e0", True), ("true", False), ("30e-1", True)],
        ),
    ],
)
def test_exact_limits(api, tmp_path, kind, maximum, rows):
    from backend.core import issue
    from backend.main import app

    kid, secret = issue(api.org, "observer", ["verify"])
    plan = {
        "revision": "test",
        "items": [f"i{i}" for i in range(len(rows))],
        "critical": ["i0"],
        "schema": {
            "type": "object",
            "properties": {"value": {"type": kind, "maximum": maximum}},
            "required": ["value"],
        },
    }
    spec = prepare(plan) | {"observer": kid, "request_id": "before"}
    job = api("POST", "verify/prepare", spec, modules=("verify",))
    expected = []
    for i, (literal, ok) in enumerate(rows):
        raw = ('{"value":' + literal + "}").encode()
        (tmp_path / f"i{i}.json").write_bytes(raw)
        expected.append(
            {
                "item": f"i{i}",
                "status": "success" if ok else "failed",
                "sha256": sha256(raw).hexdigest(),
            }
        )
    event = evaluate(plan, job, tmp_path)
    assert event["data"]["items"] == expected
    with TestClient(app, headers={"X-API-Key": secret}) as client:
        assert client.post("/v1/verify/observe", json=event).status_code == 200
    report = api("POST", "verify/" + job["id"] + "/finalize", modules=("verify",))
    assert report["decision"] != "accept"
    assert report["coverage"]["validated"] == sum(ok for _, ok in rows)
