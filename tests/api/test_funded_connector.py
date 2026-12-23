"""A cooperative DEMO provider resolves the selected quote before its effect."""

import httpx
import pytest

from tests.independent.test_t72_c2_verify import evidence, isolated  # noqa: F401
from tests.independent.test_t73_c2_coupling import coupled  # noqa: F401


@pytest.mark.parametrize("expired_at_destination", [False, True])
def test_selected_quote_rechecked_after_commit(coupled, monkeypatch, expired_at_destination):  # noqa: F811
    c = coupled
    quote = c.reserve()
    provider_quotes = {(quote["pool"], quote["quote_id"]): quote}
    effects = []

    def post(client, url, *, json, headers):
        assert c.state() == ("unknown", "unknown", 10, 1)
        selected = provider_quotes[
            (headers["X-AIS-Economic-Pool"], headers["X-AIS-Economic-Quote-Id"])
        ]
        assert (selected["operation"], selected["scope"], selected["actor"]) == (
            json["operation"],
            json["binding"],
            json["actor"],
        )
        c.authority.consume(headers["X-AIS-Recovery-Ticket"], json)
        provider_now = (
            selected["expires_ms"] if expired_at_destination else selected["expires_ms"] - 1
        )
        outcome = "rejected" if provider_now >= selected["expires_ms"] else "confirmed"
        if outcome == "confirmed":
            effects.append(json["operation"])
        signed = evidence(c.f.signer, json, outcome)
        return httpx.Response(
            200,
            json={"outcome": outcome, "signature": signed.hex()},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.Client, "post", post)
    reply = c.connector.dispatch(c.tx, "one", c.f.intent, 1)
    assert len(effects) == int(not expired_at_destination)
    with c.tx(c.f.manager) as ctx:
        c.f.rt.reconcile(ctx, c.f.operation, reply["outcome"], bytes.fromhex(reply["signature"]))
    assert c.state()[1:3] == ("unknown", 10)
    cost = {
        "org": c.f.org,
        "pool": "budget",
        "operation": c.f.operation,
        "provider": "local",
        "scope": quote["scope"],
        "unit": "DEMO-credit-v1",
        "amount": 0 if expired_at_destination else 4,
        "usage_id": "usage-final",
        "outcome": "no_effect_final" if expired_at_destination else "charged",
        "final": True,
    }
    with c.tx(c.f.manager) as ctx:
        c.e.settle_reservation(ctx, "budget", cost, c.signed(cost, "ais.economics.receipt.v1"))
    assert c.state()[1:3] == ("settled", 0)
