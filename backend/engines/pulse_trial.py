"""Prospective Pulse trials: frozen protocol, exact binomial bounds, advisory selection.

Model, stated in every result: within an arm and a stratum, the units that count are
independent Bernoulli draws with one common success probability. Exchangeability alone is
not enough (all units equal to one shared coin is exchangeable and breaks the bounds), so
correlated units, such as items sharing a fixture or a run, must be declared as one unit.
Archived results never count. Pending, unknown, expired, revoked or contradictory units can
take either value. The design is fixed: no decision before the frozen sample size.
The output is advice: it never switches a model and never grants an execution right.
"""

from bisect import bisect_left, bisect_right
from decimal import ROUND_CEILING, ROUND_FLOOR, Context, Decimal, localcontext
from math import exp, lgamma, log, log1p, pi, sin

PPM = 1_000_000
ITERATIONS = 64  # interval width 2^-64, far below one ppm
NEGLIGIBLE = 2.0**-60


def _log_pmf(k, n, p):
    if p <= 0:
        return 0.0 if k == 0 else float("-inf")
    if p >= 1:
        return 0.0 if k == n else float("-inf")
    return lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1) + k * log(p) + (n - k) * log(1 - p)


def _tail(lo, hi, n, p):
    """P(lo <= X <= hi) for X ~ Binomial(n, p).

    Probabilities only fall on both sides of the most likely count. Sum outward from the largest
    term, each from its neighbour, and stop once all the terms left weigh under 2^-60 of the sum:
    about sqrt(n) terms instead of n.
    """
    if not 0 < p < 1:
        return float(lo <= (0 if p <= 0 else n) <= hi)
    peak = min(max(int((n + 1) * p), lo), hi)
    total, odds = 1.0, p / (1 - p)
    term, k = 1.0, peak
    while k < hi and term * n > total * NEGLIGIBLE:
        term *= (n - k) / (k + 1) * odds
        total += term
        k += 1
    term, k = 1.0, peak
    while k > lo and term * n > total * NEGLIGIBLE:
        term *= k / ((n - k + 1) * odds)
        total += term
        k -= 1
    return exp(_log_pmf(peak, n, p)) * total


def _lower(successes, n, side):
    if successes == 0:
        return 0.0
    a, b = 0.0, 1.0  # P(X >= s | p) increases with p
    for _ in range(ITERATIONS):
        if int(a * PPM) == int(b * PPM):  # the rounded bound can no longer change
            break
        mid = (a + b) / 2
        a, b = (mid, b) if _tail(successes, n, n, mid) < side else (a, mid)
    return a


def _upper(successes, n, side):
    if successes == n:
        return 1.0
    a, b = 0.0, 1.0  # P(X <= s | p) decreases with p
    for _ in range(ITERATIONS):
        if -int(-a * PPM // 1) == -int(-b * PPM // 1):
            break
        mid = (a + b) / 2
        a, b = (mid, b) if _tail(0, successes, n, mid) > side else (a, mid)
    return b


def interval(sure, possible, n, alpha):
    """Exact bounds when between `sure` and `possible` of n units succeeded.

    The lower bound uses only sure successes and the upper bound every unit not known to
    have failed, each one-sided at alpha/2: valid whatever the unknown units turn out to be.
    Rounded outward to whole ppm, so coverage is never reduced.
    """
    if not (0 <= sure <= possible <= n) or not 0 < alpha < 1:
        raise ValueError("invalid_binomial")
    if n == 0:
        return 0, PPM
    lo, hi = _lower(sure, n, alpha / 2), _upper(possible, n, alpha / 2)
    return int(lo * PPM), min(PPM, -int(-hi * PPM // 1))


def clopper_pearson(successes, n, alpha):
    """Exact two-sided Clopper-Pearson bounds in ppm."""
    return interval(successes, successes, n, alpha)


def evaluate(protocol, arms):
    """Decide from per-arm, per-stratum unit outcomes in their frozen order.

    protocol: baseline, candidates, strata (weights), target_ppm, retire_below_ppm, risk_ppm,
    units_per_stratum. arms: {arm: {stratum: [outcome, ...]}}, "success", "failure" or any
    other state (unknown: either value). Fixed design: only the first units_per_stratum units
    count, and no decision is taken before every cell has them (no optional stopping).
    """
    names = [protocol["baseline"], *protocol["candidates"]]
    weights = protocol["strata"]
    size = protocol["units_per_stratum"]
    total = sum(weights.values())
    # Bonferroni over every arm and stratum; each interval is two-sided.
    alpha = protocol["risk_ppm"] / PPM / (len(names) * len(weights))
    report, missing = {}, []
    for arm in names:
        strata, low, high = {}, 0, 0
        for stratum, weight in sorted(weights.items()):
            outcomes = arms.get(arm, {}).get(stratum, [])[:size]
            n = len(outcomes)
            sure = outcomes.count("success")
            failed = outcomes.count("failure")
            lo, hi = interval(sure, n - failed, n, alpha)
            strata[stratum] = {
                "units": n,
                "successes": sure,
                "failures": failed,
                "unknown": n - sure - failed,
                "lower_ppm": lo,
                "upper_ppm": hi,
            }
            if n < size:
                missing.append({"arm": arm, "stratum": stratum, "units": n})
            low += weight * lo
            high += weight * hi
        report[arm] = {
            "strata": strata,
            "predicted_lower_ppm": low // total,
            "predicted_upper_ppm": -(-high // total),
        }
    base = report[protocol["baseline"]]
    eligible = [
        c
        for c in protocol["candidates"]
        if report[c]["predicted_lower_ppm"] > base["predicted_upper_ppm"]
        and report[c]["predicted_lower_ppm"] >= protocol["target_ppm"]
        and report[c]["predicted_upper_ppm"] >= protocol["retire_below_ppm"]
    ]
    retire, chosen = [], None
    if missing:
        decision, reasons = "interim", ["fixed_sample_incomplete"]
    else:
        retire = sorted(
            a for a in names if report[a]["predicted_upper_ppm"] < protocol["retire_below_ppm"]
        )
        if eligible:
            chosen = max(eligible, key=lambda c: (report[c]["predicted_lower_ppm"], c))
            decision, reasons = "recommend", ["lower_bound_above_baseline_and_target"]
        else:
            decision = "no_recommendation"
            reasons = ["no_candidate_separated_from_baseline_at_target"]
    # Heuristic allocation, not an optimal design: widest weighted interval among cells that
    # still need units. It changes which units are run next, never which units count.
    next_tests = sorted(
        (
            {
                "arm": arm,
                "stratum": stratum,
                "units_needed": size - cell["units"],
                "weighted_width": weights[stratum] * (cell["upper_ppm"] - cell["lower_ppm"]),
            }
            for arm in names
            for stratum, cell in report[arm]["strata"].items()
            if cell["units"] < size
        ),
        key=lambda x: (-x["weighted_width"], x["arm"], x["stratum"]),
    )[:5]
    return {
        "decision": decision,
        "recommended": chosen,
        "reasons": reasons,
        "retire": retire,
        "arms": report,
        "missing": missing,
        "next_tests": next_tests,
        "alpha_per_interval": alpha,
        "assumptions": [
            "units_independent_bernoulli_within_arm_and_stratum",
            "correlated_units_must_be_declared_as_one_unit",
            "fixed_sample_first_units_in_frozen_order",
            "unknown_units_take_either_value",
            "bonferroni_over_arms_and_strata",
            "next_tests_heuristic_allocation",
        ],
        "automatic_selection": False,
        "can_execute": False,
    }


def cell_outcomes(trial, arm, stratum, now, read_session):
    """The first frozen-horizon units in attachment and item order."""
    from backend.engines import pulse

    horizon = trial["units_per_stratum"]
    outcomes = []
    for joined in trial["sessions"]:
        if joined["arm"] != arm or joined["attached_at_us"] > now:
            continue
        data = read_session(joined["session_id"])
        current, revoked = pulse.view(data, now)
        for item in sorted(data["items"]):
            if data["strata"][item] != stratum:
                continue
            event = current.get(item)
            outcomes.append(pulse.state_of(event, revoked, now) if event else "pending")
            if len(outcomes) == horizon:
                return outcomes
    return outcomes


# Anytime-valid design. Each bound is a one-sided mixture likelihood ratio over a fixed grid of
# alternative rates (Robbins 1970; Howard, Ramdas, McAuliffe and Sekhon 2021). Under the true rate
# it is a nonnegative supermartingale that starts below 1, so by Ville's inequality it exceeds
# 2/alpha, at ANY sample size, with probability at most alpha/2. A reader may look after every
# unit and stop when the answer suits them: the bounds stay valid. The conditional model
# requires that each counted binary unit succeeds with the same probability given its past.
ANYTIME_POINTS = 512
# Jeffreys-quantile grid: denser near 0 and 1, where agent success rates live.
ANYTIME_GRID = [sin(pi * (j + 0.5) / (2 * ANYTIME_POINTS)) ** 2 for j in range(ANYTIME_POINTS)]
_GRID_LOGS = [(log(q), log1p(-q)) for q in ANYTIME_GRID]
with localcontext() as _context:
    # The binary64 grid is fixed and its smallest rate is above 2e-6; 120
    # decimal places suffice to represent each exact binary rate and complement.
    _context.prec = 120
    _DECIMAL_GRID = [(Decimal.from_float(q), 1 - Decimal.from_float(q)) for q in ANYTIME_GRID]


def _logsumexp(terms):
    top = max(terms)
    return top + log(sum(exp(t - top) for t in terms))


def _logaddexp(a, b):
    if a < b:
        a, b = b, a
    return a if b == float("-inf") else a + log1p(exp(b - a))


def _grid_bound(s, n, threshold, upper):
    """Approximate the boundary using one prefix or suffix scan in log space."""
    if (upper and s == n) or (not upper and s == 0):
        return float(upper)
    f = n - s
    terms = [s * lq + f * lr for lq, lr in _GRID_LOGS]
    cumulative = [float("-inf")] * (ANYTIME_POINTS + 1)
    if upper:
        for i, term in enumerate(terms):
            cumulative[i + 1] = _logaddexp(cumulative[i], term)
    else:
        for i in range(ANYTIME_POINTS - 1, -1, -1):
            cumulative[i] = _logaddexp(cumulative[i + 1], terms[i])
    log_count = log(ANYTIME_POINTS)
    a, b = (s / n, 1.0) if upper else (0.0, s / n)
    for _ in range(ITERATIONS):
        mid = (a + b) / 2
        if mid == a or mid == b:
            break
        index = (bisect_left if upper else bisect_right)(ANYTIME_GRID, mid)
        statistic = cumulative[index] - log_count - (s * log(mid) + f * log1p(-mid))
        rejected = statistic >= threshold
        if upper:
            a, b = (a, mid) if rejected else (mid, b)
        else:
            a, b = (mid, b) if rejected else (a, mid)
    return b if upper else a


def _directed(rounding):
    return Context(prec=32, rounding=rounding, Emin=-999999999, Emax=999999999)


def _positive_power(value, n, ctx):
    """Directed rounding of integer powers by repeated positive multiplication."""
    result = Decimal(1)
    while n:
        if n & 1:
            result = ctx.multiply(result, value)
        n >>= 1
        if n:
            value = ctx.multiply(value, value)
    return result


def _certified_endpoint(ppm, s, n, alpha, upper):
    if ppm in (0, PPM):
        return ppm == (PPM if upper else 0)
    if ppm * n < s * PPM if upper else ppm * n > s * PPM:
        return False
    floor, ceil = _directed(ROUND_FLOOR), _directed(ROUND_CEILING)
    p = ceil.divide(Decimal(ppm), Decimal(PPM))  # exact finite decimal
    f = n - s
    denominator = ceil.multiply(
        _positive_power(p, s, ceil), _positive_power(ceil.subtract(1, p), f, ceil)
    )
    target = ceil.multiply(
        denominator, ceil.divide(Decimal(2 * ANYTIME_POINTS), Decimal.from_float(alpha))
    )
    total = Decimal(0)
    for q, complement in _DECIMAL_GRID:
        if q < p if upper else q > p:
            term = floor.multiply(
                _positive_power(q, s, floor), _positive_power(complement, f, floor)
            )
            total = floor.add(total, term)
    # Rejection is certified by a lower bound on the numerator and an upper
    # bound on the likelihood denominator times 2K/alpha. On the relevant
    # side of the empirical rate, every more extreme p is also rejected.
    return total >= target


def anytime_interval(sure, possible, n, alpha):
    """Bounds valid simultaneously at every sample size, hence at any stopping time.

    Unknown units count as failures for the lower bound and as successes for the upper bound:
    each one-sided statistic only grows when an unknown unit turns out the other way, so the
    bound computed now stays valid whatever they become. The fast log inversion
    locates each endpoint. Directed Decimal arithmetic certifies the rounded
    endpoint; uncertainty widens the interval rather than reducing coverage.
    """
    if not (0 <= sure <= possible <= n) or not 0 < alpha < 1:
        raise ValueError("invalid_binomial")
    if n == 0:
        return 0, PPM
    threshold = log(2 / alpha)
    lo = int(_grid_bound(sure, n, threshold, False) * PPM)
    hi = min(PPM, -int(-_grid_bound(possible, n, threshold, True) * PPM // 1))
    if not _certified_endpoint(lo, sure, n, alpha, False):
        lo = max(0, lo - 1)
        if not _certified_endpoint(lo, sure, n, alpha, False):
            lo = 0
    if not _certified_endpoint(hi, possible, n, alpha, True):
        hi = min(PPM, hi + 1)
        if not _certified_endpoint(hi, possible, n, alpha, True):
            hi = PPM
    return lo, hi


def _certified_drift(outcomes, baseline, alpha, horizon):
    """Recompute a candidate alarm with lower bounds on every e-detector term."""
    floor, ceil = _directed(ROUND_FLOOR), _directed(ROUND_CEILING)
    p = Decimal.from_float(baseline)
    with localcontext() as ctx:
        # Called only if some grid point lies below baseline, so p is at least
        # the smallest binary64 grid point and this complement is exact.
        ctx.prec = 120
        complement = 1 - p
    below = [(q, r) for q, r in _DECIMAL_GRID if q < p]
    success = [floor.divide(q, p) for q, _ in below]
    failure = [floor.divide(r, complement) for _, r in below]
    boundary = ceil.divide(Decimal(ANYTIME_POINTS * horizon), Decimal.from_float(alpha))
    ratios = [Decimal(0)] * len(below)
    for t, outcome in enumerate(outcomes[:horizon], start=1):
        factors = failure if outcome == "failure" else success
        total = Decimal(0)
        for i, factor in enumerate(factors):
            ratios[i] = floor.multiply(floor.add(1, ratios[i]), factor)
            total = floor.add(total, ratios[i])
        if total >= boundary:
            return t
    return None


def drift_alarm(outcomes, baseline, alpha, horizon):
    """First unit (1-based) at which the success rate is shown to have fallen below baseline.

    Shiryaev-Roberts e-detector (Shin, Ramdas and Rinaldo 2024) with the same grid mixture over
    rates below the baseline: R_t = sum over q of (R_{t-1,q} + 1) * LR_q(x_t) / K. While every
    unit succeeds with probability at least the baseline, E[R_t] <= t, so with the threshold
    horizon/alpha the probability of any false alarm by `horizon` is at most alpha (apply Ville to R_t + horizon - t).
    Unknown units count as successes, which can only delay an alarm. A candidate
    crossing is checked with directed rounding before an alarm is returned.
    None: no certified alarm.
    """
    if not 0 < baseline < 1 or not 0 < alpha < 1 or horizon < 1:
        raise ValueError("invalid_drift")
    below = [q for q in ANYTIME_GRID if q < baseline]
    if not below:
        return None
    # In a trial the sum prior to each step is below K*horizon/alpha.
    # Therefore even its largest term after a failure is bounded by
    # (1 + K*horizon/alpha)/(1-baseline). Work directly on that scale,
    # falling back to the log recurrence for extreme standalone parameters.
    boundary = ANYTIME_POINTS * horizon / alpha
    if boundary < 1e200:
        success = [q / baseline for q in below]
        failure = [(1 - q) / (1 - baseline) for q in below]
        ratios = [0.0] * len(below)
        for t, outcome in enumerate(outcomes[:horizon], start=1):
            factors = failure if outcome == "failure" else success
            ratios = [(1.0 + r) * g for r, g in zip(ratios, factors, strict=True)]
            if sum(ratios) >= boundary:
                return _certified_drift(outcomes, baseline, alpha, horizon)
        return None
    up = [log(q / baseline) for q in below]
    down = [log((1 - q) / (1 - baseline)) for q in below]
    threshold = log(horizon / alpha)
    stats = [float("-inf")] * len(below)  # log R_{t,q}
    for t, outcome in enumerate(outcomes[:horizon], start=1):
        step = down if outcome == "failure" else up
        stats = [
            (log1p(exp(r)) if r < 30 else r + log1p(exp(-r))) + g
            for r, g in zip(stats, step, strict=True)
        ]
        if _logsumexp(stats) - log(ANYTIME_POINTS) >= threshold:
            return _certified_drift(outcomes, baseline, alpha, horizon)
    return None
