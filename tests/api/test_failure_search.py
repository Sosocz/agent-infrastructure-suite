"""FailureBank search: same comparisons as before, now made by PostgreSQL, and fair to the other organizations."""

import random

import pytest
from sqlalchemy import text


def record(api, task, environment, method="m"):
    spec = {"task": task, "environment": environment, "model": "v1", "method": method, "cause": "c"}
    key = api("POST", "failures", spec)["id"]
    resolution = {"method": "fix", "sha256": "a" * 64}
    api("POST", f"failures/{key}/resolution", resolution, role="observer")
    return key


def test_environments_compare_like_the_reference(api):
    def reference(candidate, requested, keys):
        if not keys:
            return candidate == requested
        return (
            isinstance(candidate, dict)
            and isinstance(requested, dict)
            and all(k in candidate and candidate[k] == requested.get(k) for k in keys)
        )

    draw = random.Random(7)
    policies = {"p1": ["os"], "p2": ["os", "python"], "free": None}
    for method, keys in policies.items():
        if keys:
            api("POST", "failures/compatibility", {"method": method, "keys": keys})
    environments = ["linux", "windows", {"os": "linux"}, {"python": "py313"}]
    environments += [
        {"os": o, "python": p} for o in ("linux", "windows") for p in ("py312", "py313")
    ]
    environments += [{"os": "linux", "python": "py313", "gpu": "none"}]
    stored = []
    for _ in range(45):
        method, environment = draw.choice(list(policies)), draw.choice(environments)
        stored.append((record(api, "upload reset", environment, method), environment, method))
    for requested in environments:
        for method in (None, *policies):
            query = {"query": "reset", "environment": requested, "method": method, "limit": 100}
            found = {r["id"] for r in api("POST", "failures/search", query)}
            assert found == {
                key
                for key, environment, m in stored
                if method in (None, m) and reference(environment, requested, policies[m])
            }


def test_results_keep_order_score_and_resolution(api):
    near = record(api, "upload reset", "linux")
    far = record(api, "upload reset by the remote peer", "linux")
    api(
        "POST",
        "failures",
        {"task": "upload reset", "environment": "linux"}
        | dict.fromkeys(("model", "method", "cause"), "x"),
    )
    rows = api("POST", "failures/search", {"query": "Upload RESET", "environment": "linux"})
    assert [(r["id"], r["score"]) for r in rows] == [(near, 1.0), (far, 2 / 6)]
    assert rows[0]["resolution"] == {"method": "fix", "sha256": "a" * 64}
    assert api("POST", "failures/search", {"query": "nothing", "environment": "linux"}) == []


@pytest.mark.parametrize("large", [True, False])
def test_one_large_search_at_a_time(api, db, monkeypatch, large):
    from backend.modules import failure_bank

    key = record(api, "upload reset", "linux")
    monkeypatch.setattr(failure_bank, "LARGE_SEARCH", 1 if large else 1000)
    query = {"query": "reset", "environment": "linux"}
    org = api("GET", "capabilities")["organization"]
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org', :o, true)"), {"o": org})
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('failures/search/' || :o, 0))"),
            {"o": org},
        )
        if large:
            api("POST", "failures/search", query, code=429)
        else:
            assert api("POST", "failures/search", query)[0]["id"] == key
    assert api("POST", "failures/search", query)[0]["id"] == key
