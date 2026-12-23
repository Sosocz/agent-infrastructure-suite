"""Rank already tenant-filtered cases. The caller must enforce the same sampling frame."""

import re
import unicodedata
from heapq import nsmallest

WORDS = re.compile(r"\w+")


def tokens(value):
    if value.isascii():  # NFKC leaves it unchanged and folding is lowering
        return set(WORDS.findall(value.lower()))
    return set(WORDS.findall(unicodedata.normalize("NFKC", value).casefold()))


def search(cases, query: str, environment: str, limit: int = 10) -> list[dict]:
    if not environment.strip():
        raise ValueError("invalid_search")
    own = ((case["id"], case["task"]) for case in cases if case["environment"] == environment)
    return rank(own, query, limit)


def rank(cases, query, limit):
    """Best Jaccard similarity first, then smallest ID. `cases` are (ID, text) pairs."""
    terms = tokens(query)
    if not terms or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("invalid_search")
    size = len(terms)

    def matches():
        for key, task in cases:
            candidate = tokens(task)
            shared = len(terms & candidate)
            if shared:
                # Exact order: two different ratios of counts under 2^26 never round to one float.
                yield (-shared / (size + len(candidate) - shared), key)

    return [{"id": key, "score": -neg} for neg, key in nsmallest(limit, matches())]


def wilson(failed, n):
    from math import sqrt
    from statistics import NormalDist

    if n > 2**53 - 1:
        raise ValueError("count_out_of_range")
    z = NormalDist().inv_cdf(0.975)
    center = failed + z * z / 2
    radius = z * sqrt(failed * (1 - failed / n) + z * z / 4)
    return [
        0.0 if failed == 0 else (center - radius) / (n + z * z),
        1.0 if failed == n else (center + radius) / (n + z * z),
    ]


def risk(failures: int, successes: int | None) -> dict:
    """Posterior moments with a Beta(1,1) prior. No estimate without a sample."""
    if (
        type(failures) is not int
        or failures < 0
        or (successes is not None and (type(successes) is not int or successes < 0))
    ):
        raise ValueError("invalid_count")
    n = None if successes is None else failures + successes
    if not n:
        return {"sample": n, "mean": None, "variance": None, "wilson_95": None}
    a, b = 1 + failures, 1 + successes
    return {
        "sample": n,
        "mean": a / (n + 2),
        "wilson_95": wilson(failures, n),
        "variance": a * b / ((n + 2) ** 2 * (n + 3)),
    }


def anytime_hoeffding(failures, n, alpha=0.05):
    """Simultaneous bound for prefixes of one fixed IID Bernoulli cohort."""
    from math import log, pi, sqrt

    if (
        type(failures) is not int
        or type(n) is not int
        or not 1 <= n <= 2**53 - 1
        or not 0 <= failures <= n
        or type(alpha) not in (int, float)
        or not 0 < alpha < 1
    ):
        raise ValueError("invalid_observations")
    # Log form avoids underflow of alpha_n at very small alpha.
    radius = sqrt((2 * log(n) + log(pi * pi / 3) - log(alpha)) / (2 * n))
    return [max(0.0, failures / n - radius), min(1.0, failures / n + radius)]
