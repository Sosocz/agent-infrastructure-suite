"""Independent boundary checks for the temporal monitor."""

from itertools import product
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


def test_dispatch_window_and_conflicting_outcome(db):
    from backend.modules.runtime import advance, initial

    def append(state, at, kind, expiry=None):
        event = SimpleNamespace(
            binding_sha256="binding", at_ms=at, seq=state["seq"] + 1, kind=kind, expires_ms=expiry
        )
        return advance(state, event, "binding")

    for start, expiry, dispatch in product(range(5), repeat=3):
        approved = append(initial(), start, "approval_observed", expiry)
        if dispatch < start:
            with pytest.raises(HTTPException) as exc:
                append(approved, dispatch, "dispatched")
            assert exc.value.status_code == 409
            continue
        sent = append(approved, dispatch, "dispatched")
        applied = append(sent, dispatch, "applied")
        assert applied["effect"] == ("APPLIED" if dispatch < expiry else "UNKNOWN")
        assert bool(applied["violation"]) == (dispatch >= expiry)
        cancelled = append(applied, dispatch, "cancel_requested")
        assert cancelled["effect"] == applied["effect"]
        conflict = append(cancelled, dispatch, "refused")
        assert conflict["effect"] == "UNKNOWN" and conflict["violation"]
        assert append(conflict, dispatch, "applied")["violation"] == conflict["violation"]
