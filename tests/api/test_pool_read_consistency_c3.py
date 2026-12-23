"""A revocation between SQL statements must not mix two pool snapshots."""

from tests.api.test_t77_pool import orgs, run_trial  # noqa: F401


def test_pooled_read_and_concurrent_revocation_are_consistent(orgs, monkeypatch):  # noqa: F811
    from backend.core import Context

    a, b = orgs["A"], orgs["B"]
    first, second = run_trial(a, units=2), run_trial(b, units=2)
    a["manager"].pulse.pool_trial(first, partners=[b["org"]], min_contributors=2)
    b["manager"].pulse.pool_trial(second, partners=[a["org"]], min_contributors=2)
    original = Context.sql
    revoked = False

    def interleave(self, statement, **args):
        nonlocal revoked
        result = original(self, statement, **args)
        if (
            self.org == a["org"]
            and not revoked
            and statement.lstrip().startswith(
                ("SELECT c.org, c.min_contributors", "SELECT org, min_contributors")
            )
        ):
            revoked = True
            b["manager"].pulse.revoke_trial_pool(second)
        return result

    monkeypatch.setattr(Context, "sql", interleave)
    snapshot = a["manager"].pulse.pooled_trial(first)
    assert revoked
    assert snapshot["status"] == "pooled" and snapshot["contributors"] == 2
    assert snapshot["arms"]["cand"]["strata"]["easy"]["units"] == 4
    assert a["manager"].pulse.pooled_trial(first)["status"] == "insufficient_contributors"
