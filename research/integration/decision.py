"""Offline federation experiment. No production authorization or implicit success."""

from itertools import product

from backend.engines import failures, trust

DIMENSIONS = (
    "coverage",
    "contract",
    "economics",
    "failures",
    "datasets",
    "transfers",
    "experiments",
    "knowledge",
)


def assess_all(evidence):
    """Fixed eight-product research profile. Unprovided observations stay unknown."""
    if set(evidence).difference(DIMENSIONS):
        raise ValueError("unknown_dimension")
    return trust.assess({name: evidence.get(name) for name in DIMENSIONS})


def risk_check(failed, succeeded, *, upper_limit):
    """Wilson interval on comparable Bernoulli trials, separate from the posterior."""
    if type(upper_limit) not in (int, float) or not 0 <= upper_limit <= 1:
        raise ValueError("invalid_limit")
    posterior = failures.risk(failed, succeeded)
    n = posterior["sample"]
    if not n:
        return {"posterior": posterior, "wilson_95": None, "check": None}
    low, high = posterior["wilson_95"]
    decision = True if high <= upper_limit else False if low > upper_limit else None
    return {"posterior": posterior, "wilson_95": [low, high], "check": decision}


def exhaustive():
    counts = {"reject": 0, "unknown": 0, "accept": 0}
    for values in product((False, None, True), repeat=len(DIMENSIONS)):
        checks = dict(zip(DIMENSIONS, values, strict=True))
        decision = assess_all(checks)
        expected = "accept" if all(values) else "reject" if False in values else "unknown"
        if decision["decision"] != expected:
            raise AssertionError((checks, decision))
        counts[expected] += 1
    return counts


if __name__ == "__main__":
    print(exhaustive())
    print(risk_check(1, 99, upper_limit=0.05))
