from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.fixture
def dataset(api):
    body = {
        "content_b64": b64encode(b"rows").decode(),
        "source": "survey",
        "license": "CC0-1.0",
        "personal_data": True,
    }
    return "datasets/" + api("POST", "datasets/register", body)["id"] + "/privacy"


def ask(name, rho=100_000, **values):
    return {
        "request_id": name,
        "rho_micro": rho,
        "sensitivity_squared": 1,
        "statistics": values or {"adults": 5000},
    }


def test_budget_is_spent_never_refilled_and_replays_are_identical(api, dataset):
    assert api("POST", dataset + "/releases", ask("early"), code=404)
    api("POST", dataset, {"rho_micro": 250_000, "unit": "person"})
    first = api("POST", dataset + "/releases", ask("r1", adults=5000, minors=40))
    assert abs(first["statistics"]["adults"] - 5000) < 100
    # Same request, even with other true values: the first noisy answer, no new draw or charge.
    again = api("POST", dataset + "/releases", ask("r1", adults=1, minors=2))
    assert again == first
    assert api("POST", dataset + "/releases", ask("r1", rho=1), code=409)
    api("POST", dataset + "/releases", ask("r2"))
    refused = api("POST", dataset + "/releases", ask("r3"), code=409)
    assert refused["detail"] == "privacy_budget_exhausted"
    ledger = api("GET", dataset)
    assert (ledger["spent_rho_micro"], ledger["releases"]) == (200_000, 2)
    assert 0 < ledger["guarantee"]["epsilon_spent"] < ledger["guarantee"]["epsilon_if_fully_spent"]
    api("POST", dataset, {"rho_micro": 300_000, "unit": "person"}, code=409)
    api("POST", dataset, {"rho_micro": 199_999, "unit": "person"}, code=409)
    api("POST", dataset, {"rho_micro": 250_000, "unit": "household"}, code=409)
    assert (
        api("POST", dataset, {"rho_micro": 200_000, "unit": "person"})["remaining_rho_micro"] == 0
    )


def test_concurrent_releases_never_overspend(api, dataset):
    api("POST", dataset, {"rho_micro": 500_000, "unit": "person"})

    def one(i):
        try:
            return api("POST", dataset + "/releases", ask(f"c{i}"))
        except AssertionError as exc:
            assert "privacy_budget_exhausted" in str(exc)

    with ThreadPoolExecutor(8) as pool:
        served = [r for r in pool.map(one, range(16)) if r]
    assert len(served) == 5
    assert api("GET", dataset)["remaining_rho_micro"] == 0


def test_true_values_are_not_stored(api, dataset, db):
    from sqlalchemy import text

    api("POST", dataset, {"rho_micro": 1_000, "unit": "person"})
    secret = 987_654_321_987
    noisy = api("POST", dataset + "/releases", ask("s", rho=1_000, secret=secret))
    assert noisy["statistics"]["secret"] != secret or noisy["noise"]["half_width_95"] > 40
    with db.begin() as conn:
        conn.execute(text("SELECT set_config('suite.org',:o,true)"), {"o": api.org})
        rows = conn.execute(
            text("SELECT body::text FROM resources WHERE kind LIKE 'privacy%' AND org=:o"),
            {"o": api.org},
        ).scalars()
        texts = list(rows)
    assert len(texts) == 2
    if noisy["statistics"]["secret"] != secret:
        assert all(str(secret) not in t for t in texts)


def test_roles_isolation_and_bounds(api, dataset):
    api("POST", dataset, {"rho_micro": 1000, "unit": "person"})
    assert api("GET", dataset, role="reader")["rho_micro"] == 1000
    api("POST", dataset + "/releases", ask("x", rho=10), role="reader", code=403)
    api("GET", dataset, tenant="0" * 32, code=404)
    api("POST", dataset + "/releases", ask("x", rho=0), code=422)
    api("POST", dataset + "/releases", ask("x", rho=10) | {"sensitivity_squared": 0}, code=422)
