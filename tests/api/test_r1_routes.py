from base64 import b64encode
from hashlib import sha256
from urllib.parse import urlencode

from fastapi.testclient import TestClient


def encoded(data):
    return b64encode(data).decode()


def test_stream(api):
    from backend.core import issue
    from backend.main import app

    raw = b"x" * 131072 + b"tail"
    passport = api(
        "POST",
        "datasets/register",
        {"source": "lab", "content_b64": encoded(raw), "license": "MIT", "personal_data": False},
    )
    key = issue(api.org, "reader", ["datasets"])[1]
    with TestClient(app) as client:
        response = client.post(
            "/v1/datasets/fingerprint-stream?index=2",
            content=raw,
            headers={"X-API-Key": key, "Content-Type": "application/octet-stream"},
        )
    assert response.status_code == 200, response.text
    proof = response.json()
    path = "datasets/" + passport["id"] + "/verify-block"
    block = {"index": 2, "path": proof["path"], "content_b64": encoded(b"tail")}
    assert api("POST", path, block, "reader")["matches"]
    assert not api("POST", path, block | {"index": 1})["matches"]


def test_observations(api):
    cohort = dict.fromkeys(
        [
            "method",
            "task",
            "model_version",
            "tools_version",
            "environment",
            "protocol",
            "period",
            "success_rule",
        ],
        "same",
    )
    entry = {"attempt_id": "a", "failed": True, "cohort": cohort}
    path = "failures/attempts"
    api("POST", path, entry, code=403)
    result = api("POST", path, entry, "observer")
    assert not result["duplicate"]
    assert api("POST", path, entry, "observer")["duplicate"]
    api("POST", path, entry | {"failed": False}, "observer", code=409)
    api("POST", path, entry | {"failed": False, "attempt_id": "b"}, "observer")
    api("POST", path, entry | {"cohort": cohort | {"protocol": "new"}}, "observer")
    report = api("GET", "failures/cohorts/" + result["cohort_id"])
    assert report["risk"]["sample"] == 2 and report["anytime_95"] == [0, 1]
    low, high = report["exact_95_ppm"]
    wide_low, wide_high = report["anytime_exact_95_ppm"]
    assert 0 <= wide_low <= low < high <= wide_high <= 1_000_000


def test_two_clocks(api):
    start = "2025-03-01T00:00:00Z"
    key = api(
        "POST",
        "knowledge",
        {"version": "v1", "source": "lab", "ttl_seconds": 60, "valid_from": start},
    )["id"]
    path = "knowledge/" + key
    old = api("GET", path + "/history")[0]
    api(
        "POST",
        path + "/refresh",
        {"version": "v2", "valid_from": start, "valid_until": "2025-03-01T00:00:40Z"},
    )
    records = api("GET", path + "/history")
    assert records[0] == old

    def at(known, valid=start):
        return api("GET", path + "/as-of?" + urlencode({"as_known_at": known, "valid_at": valid}))

    assert at(start)["status"] == "unknown"
    assert at(old["at"])["version"] == "v1"
    assert at(records[1]["at"])["version"] == "v2"
    assert at(records[1]["at"], "2025-03-01T01:00:40+01:00")["version"] == "v1"
    assert at(records[1]["at"], "2025-03-01T00:01:00Z")["status"] == "expired"
    api(
        "POST",
        path + "/refresh",
        {"version": "v3", "valid_from": start, "valid_until": start},
        code=422,
    )
    assert api("GET", path + "/history") == records


def test_reuse(api):
    key = api("POST", "knowledge", {"version": "v1", "source": "lab", "ttl_seconds": 3600})["id"]
    dag = {"a": [], "b": ["a"], "c": ["a"], "d": ["b", "c"], "effect": ["a"]}
    blobs = {i: i.encode() for i in dag}
    hashes = {i: sha256(data).hexdigest() for i, data in blobs.items()}
    fields = dict.fromkeys(
        ["inputs", "code", "rule", "tool", "configuration", "parameters"], "a" * 64
    )
    versions = {
        i: fields | {"deterministic": True, "parents": {p: hashes[p] for p in parents}}
        for i, parents in dag.items()
    }
    versions["b"]["sources"] = {key: "v1"}
    manifest = {
        "goal": "diamond",
        "dependencies": dag,
        "completed": list(dag),
        "artifacts": hashes,
        "versions": versions,
        "external": ["effect"],
    }
    stored = api("POST", "transfers/export", manifest)
    path = "transfers/" + stored["id"] + "/revalidate"
    payload = {
        "current": versions,
        "authorized": list(dag),
        "content_b64": {k: encoded(v) for k, v in blobs.items()},
    }
    result = api("POST", path, payload)
    assert result["reusable"] == list("abcd")
    assert result["manual"] == ["effect"] and not result["plan"]["ready"]
    api("POST", path, payload, modules=("transfers",), code=403)
    api("POST", path, payload, role="reader", code=403)
    changed = versions | {"a": versions["a"] | {"code": "b" * 64}}
    assert not api("POST", path, payload | {"current": changed})["reusable"]
    assert api("POST", path, payload | {"authorized": ["a", "c", "d"]})["reusable"] == ["a", "c"]
    for flag in (None, False):
        uncertain = versions | {"b": versions["b"] | {"deterministic": flag}}
        other = api("POST", "transfers/export", manifest | {"versions": uncertain})
        rechecked = api(
            "POST", "transfers/" + other["id"] + "/revalidate", payload | {"current": uncertain}
        )
        assert rechecked["determinism_unconfirmed"] == ["b"]
        assert rechecked["reusable"] == ["a", "c"]
    bad = payload["content_b64"] | {"c": encoded(b"z")}
    assert api("POST", path, payload | {"content_b64": bad})["reusable"] == ["a", "b"]
    api("POST", "knowledge/" + key + "/refresh", {"version": "v2"})
    after = api("POST", path, payload)
    assert after["invalid_sources"] == {"b": [key]}
    assert after["reusable"] == ["a", "c"]
    assert after["revalidate"] == ["b", "d", "effect"]


def test_decimal(api):
    body = {
        "hypothesis": "decimal",
        "code_sha256": "b" * 64,
        "image_sha256": "c" * 64,
        "dataset_sha256": "d" * 64,
        "model": "m",
        "seed": 3,
        "abs_tol": "0.2",
    }
    path = "experiments/" + api("POST", "experiments", body)["id"]
    for side, x in [("reference", "0.1"), ("observed", "0.3")]:
        api("POST", path + "/metrics", {"series": side, "values": [x], "inputs_sha256": "a" * 64})
    assert api("GET", path + "/compare")["relation"] == "within_declared_tolerance"
