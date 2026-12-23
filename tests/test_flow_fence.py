"""Lease + fence revocation across a partition boundary: the bound m_s + m_c >= skew (T88)."""

from research.program.flow_fence import explore


def test_safe_at_the_bound_and_unsafe_below_it():
    assert explore(1, 0, 1, horizon=6)[1] is None
    assert explore(1, 1, 0, horizon=6)[1] is None
    assert explore(1, 0, 0, horizon=6)[1] is not None
    assert explore(2, 1, 0, horizon=6)[1] is not None


def test_declaring_on_timeout_without_a_lease_is_unsafe():
    _, bad = explore(1, 2, 2, use_lease=False)
    assert bad is not None and len(bad) <= 3
