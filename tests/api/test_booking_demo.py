"""Exercise the documented demo over real loopback sockets and PostgreSQL."""


def test_funded_booking_handoff(db):
    from demos.recover_booking import run

    result = run()
    assert result["external_bookings"] == result["blocked_resends"] == 1
    assert result["after_disconnect"] == "unknown"
    assert result["final"] == "confirmed"
    assert result["contract"] == "accept"
    assert result["replay"] and result["journal_rebuild"]
    assert result["credits_held_after_disconnect"] == 10
    assert result["credits_spent"] == 7
    assert result["credits_free"] == 93
    assert result["sync_epochs"] == [1, 2]
    assert result["sync_state"] == "reviewed"
