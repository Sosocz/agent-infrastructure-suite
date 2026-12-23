"""Compatibility imports for the R5-B/C study."""

from fractions import Fraction

from backend.engines.independence import disjoint, trace

__all__ = ["disjoint", "joint_bounds", "trace"]


def joint_bounds(marginals):
    """Sharp bounds for the intersection given exact marginals, in a single attempt."""
    values = tuple(marginals)
    if not values or any(type(p) not in (Fraction, int) or not 0 <= p <= 1 for p in values):
        raise ValueError("exact_marginals_required")
    return max(0, 1 - sum(1 - p for p in values)), min(values)
