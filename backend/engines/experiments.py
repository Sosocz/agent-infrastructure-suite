"""Paired numeric comparisons. Do not execute code from a supplied manifest."""

import re
from fractions import Fraction
from math import isfinite
from statistics import mean, stdev

DECIMAL = r"^-?(0|[1-9][0-9]*)([.][0-9]+)?$"


def number(x):
    if isinstance(x, str):
        return len(x) <= 128 and re.fullmatch(DECIMAL, x) is not None
    return (type(x) is int and x.bit_length() <= 1023) or (type(x) is float and isfinite(x))


def compare(reference, observed, *, abs_tol=0.0, rel_tol=0.0) -> dict:
    if not reference or len(reference) != len(observed):
        raise ValueError("unaligned_metrics")
    if (
        not number(abs_tol)
        or not number(rel_tol)
        or Fraction(abs_tol) < 0
        or not 0 <= Fraction(rel_tol) < 1
    ):
        raise ValueError("invalid_tolerance")
    absolute, relative = Fraction(abs_tol), Fraction(rel_tol)
    differences = []
    errors = []
    equal = True
    for index, (a, b) in enumerate(zip(reference, observed, strict=True)):
        if not number(a) or not number(b):
            raise ValueError("invalid_metric")
        # Compare exactly in the received representation, before any display rounding.
        left, right = Fraction(a), Fraction(b)
        exact = right - left
        equal = equal and not exact
        mismatch = abs(exact) > max(absolute, relative * max(abs(left), abs(right)))
        try:
            delta = exact.numerator if type(a) is int and type(b) is int else float(exact)
        except OverflowError as exc:
            raise ValueError("metric_overflow") from exc
        if not number(delta):
            raise ValueError("invalid_metric")
        differences.append(delta)
        if mismatch:
            errors.append(index)
    try:
        sd = stdev(differences) if len(differences) > 1 else None
    except OverflowError as exc:
        raise ValueError("metric_overflow") from exc
    if sd is not None and not isfinite(sd):
        raise ValueError("metric_overflow")
    return {
        "relation": "different" if errors else "exact" if equal else "within_declared_tolerance",
        "within_tolerance": not errors,
        "mismatches": errors,
        "pairs": len(differences),
        "mean_delta": mean(differences),
        "sample_sd": sd,
    }
