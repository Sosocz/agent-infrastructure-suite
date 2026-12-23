"""Closed-world contract evaluation. Unknown clauses must never be silently ignored."""

from datetime import timedelta
from fractions import Fraction

ALLOWED = {
    "job_id",
    "minimum_coverage",
    "deadline_seconds",
    "maximum_cost_micros",
    "output_format",
    "human_review",
}


def verdict(rules, *, done, total, elapsed, bill, settled, reviewed, formats, critical_missing=()):
    if set(rules) - ALLOWED or "minimum_coverage" not in rules:
        raise ValueError("invalid_rules")
    if any(type(n) is not int or n < 0 for n in (done, total, bill)) or not total or done > total:
        raise ValueError("invalid_facts")
    if type(settled) is not bool or type(reviewed) is not bool or elapsed < timedelta():
        raise ValueError("invalid_facts")
    if type(rules.get("human_review", False)) is not bool:
        raise ValueError("invalid_review")
    cap = rules.get("maximum_cost_micros")
    deadline = rules.get("deadline_seconds")
    if cap is not None and (type(cap) is not int or cap < 0):
        raise ValueError("invalid_cap")
    if deadline is not None and (type(deadline) is not int or not 1 <= deadline <= 31536000):
        raise ValueError("invalid_deadline")
    threshold = Fraction(str(rules["minimum_coverage"]))
    if not 0 < threshold <= 1:
        raise ValueError("invalid_threshold")
    violations = []
    if critical_missing:
        violations.append("critical_missing")
    if done * threshold.denominator < total * threshold.numerator:
        violations.append("coverage")
    if rules.get("deadline_seconds") and elapsed > timedelta(seconds=rules["deadline_seconds"]):
        violations.append("deadline")
    if rules.get("maximum_cost_micros") is not None:
        if not settled:
            violations.append("cost_unconfirmed")
        if bill > rules["maximum_cost_micros"]:
            violations.append("cost")
    if rules.get("human_review") and not reviewed:
        violations.append("review")
    if rules.get("output_format") and ("unknown" in formats or formats != {rules["output_format"]}):
        violations.append("format")
    return violations
