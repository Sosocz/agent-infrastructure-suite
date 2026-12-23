"""R15 (experimental): risk-limiting sequential audit of a finite population, exact arithmetic.

Setting: N items, each with a fixed binary label (defect or not) that an exact check reveals at a cost.
The claim to confirm is "at most m0 defects" (for coverage: at most N - ceil(target * N) claimed items
without proof). Items are checked in a uniformly random order committed AFTER the claim is frozen.
The only randomness is that order; labels are not assumed independent.

Outcomes never mix two kinds of guarantee:
- ``refuted``     : m0 + 1 defects observed. Exact, no statistical risk.
- ``certified``   : the confidence sequence excludes every count > m0. Statistical: the probability
                    that a false claim is ever certified is at most ``alpha`` (risk limit).
- ``proved``      : the observed items alone exclude every count > m0. Exact.
- ``continue``    : keep checking. When the budget ends, the remaining items are checked
                    exhaustively, which ends in an exact verdict (risk-limiting audit, Stark 2008).

Sequential rule (default): prior-posterior-ratio confidence sequence for sampling without replacement
(Waudby-Smith & Ramdas, NeurIPS 2020, arXiv 2006.04347) with a beta-binomial prior Beta(a, b) on the
defect count. For t checks with k defects, R_t(m) = C(N,t) C(t,k) B(k+a, t-k+b) / B(a,b) / f(m),
f(m) = C(m,k) C(N-m, t-k). Count m is excluded when R_t(m) >= 1/alpha (Ville's inequality). f is
log-concave in m, so the largest f over the null region is found from its adjacent ratio. Valid under optional
stopping, at every t. The prior changes power, never validity; it must be fixed before the audit.

Planned-look rule: exact one-sided hypergeometric test at pre-registered sample sizes, alpha split
equally over the looks (union bound). Valid only at those sizes.
"""

from fractions import Fraction
from hashlib import sha256
from math import ceil, comb

EXPERIMENTAL = True


def reevaluation_plan(strata, cap_ppm):
    """Choose conditional reevaluation targets. This calculation never certifies observations."""
    unit = 1_000_000
    names = sorted(strata)
    if not 1 <= len(names) <= 128 or type(cap_ppm) is not int or not 0 <= cap_ppm <= unit:
        raise ValueError("invalid_reevaluation")
    base = 0
    gains, costs = {}, {}
    mass = 0
    for name in names:
        row = strata[name]
        w, u, v, cost = (
            row[k] for k in ("mass_ppm", "transported_upper_ppm", "fresh_target_ppm", "cost_micros")
        )
        u = unit if u is None else u
        if (
            any(type(x) is not int for x in (w, u, v, cost))
            or not 1 <= w <= unit
            or not 0 <= u <= unit
            or not 0 <= v <= unit
            or not 0 <= cost <= 10**9
        ):
            raise ValueError("invalid_stratum")
        mass += w
        base += w * u
        if v < u:
            gains[name], costs[name] = w * (u - v), cost
    if mass != unit:
        raise ValueError("invalid_target_mass")
    need = base - cap_ppm * unit
    result = {
        "scope": "conditional_reevaluation_targets_only",
        "authorizes_action": False,
        "loss_denominator": unit * unit,
        "baseline_loss_numerator": base,
        "target_loss_numerator": cap_ppm * unit,
        "best_possible_loss_numerator": base - sum(gains.values()),
    }

    def finish(selected, lower, status, method):
        selected = sorted(selected)
        cost = sum(costs[n] for n in selected)
        loss = base - sum(gains[n] for n in selected)
        return result | {
            "status": status,
            "method": method,
            "selected": selected,
            "cost_micros": cost,
            "cost_lower_bound_micros": lower,
            "planned_loss_numerator": loss,
        }

    if need <= 0:
        return finish([], 0, "optimal", "already_within_target")
    if sum(gains.values()) < need:
        return result | {
            "status": "infeasible",
            "method": "all_improvements",
            "selected": [],
            "cost_micros": None,
            "cost_lower_bound_micros": None,
            "planned_loss_numerator": None,
        }

    # Fractional knapsack is a lower bound for integer cost. Rounding up is safe.
    # The same ordered prefix supplies an independently feasible integer witness.
    selected, remaining, relaxed = [], need, Fraction(0)
    for name in sorted(gains, key=lambda n: (Fraction(costs[n], gains[n]), n)):
        selected.append(name)
        relaxed += Fraction(costs[name] * min(remaining, gains[name]), gains[name])
        remaining -= gains[name]
        if remaining <= 0:
            break
    lower = ceil(relaxed)
    best_cost = sum(costs[n] for n in selected)
    if lower == best_cost:
        return finish(selected, lower, "optimal", "fractional_bound")
    try:
        from ortools.sat.python import cp_model
    except ImportError:
        return finish(selected, lower, "feasible", "greedy")

    model = cp_model.CpModel()
    take = {n: model.new_bool_var(n) for n in sorted(gains)}
    model.add(sum(gains[n] * take[n] for n in take) >= need)
    spend = sum(costs[n] * take[n] for n in take)
    model.add(spend >= lower)
    model.add(spend <= best_cost)
    model.minimize(spend)
    for n, var in take.items():
        model.add_hint(var, int(n in selected))
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.max_time_in_seconds = 0.25
    solver.parameters.random_seed = 39
    status = solver.solve(model)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        chosen = [n for n, var in take.items() if solver.value(var)]
        if status == cp_model.OPTIMAL:
            lower = sum(costs[n] for n in chosen)
        return finish(
            chosen, lower, "optimal" if status == cp_model.OPTIMAL else "feasible", "cp_sat"
        )
    return finish(selected, lower, "feasible", "greedy")


def _alpha(alpha):
    value = alpha if isinstance(alpha, Fraction) else Fraction(str(alpha))
    if not 0 < value < 1:
        raise ValueError("invalid_alpha")
    return value


def _check(population, tolerance, checked=0, defects=0):
    if (
        type(population) is not int
        or type(tolerance) is not int
        or type(checked) is not int
        or type(defects) is not int
        or not 0 <= tolerance < population
        or not 0 <= defects <= checked <= population
    ):
        raise ValueError("invalid_audit_input")


def _beta(x, y):
    """B(x, y) for positive integers, exact."""
    return Fraction(1, (x + y - 1) * comb(x + y - 2, x - 1))


def _f(population, checked, defects, m):
    return comb(m, defects) * comb(population - m, checked - defects)


def _argmax_f(population, checked, defects, lo, hi):
    """First mode in [lo, hi]. The adjacent ratio is <= 1 iff t*(m+1) >= k*(N+1)."""
    if not checked:
        return lo
    first = (defects * (population + 1) - 1) // checked
    return min(hi, max(lo, first))


def ppr_certifies(population, tolerance, alpha, checked, defects, prior=(1, 1)) -> str:
    """'proved', 'certified', 'refuted' or 'continue' after ``checked`` items with ``defects``."""
    _check(population, tolerance, checked, defects)
    alpha = _alpha(alpha)
    a, b = prior
    if type(a) is not int or type(b) is not int or a < 1 or b < 1:
        raise ValueError("invalid_prior")
    n, t, k, m1 = population, checked, defects, tolerance + 1
    if k >= m1:
        return "refuted"
    lo, hi = max(m1, k), n - (t - k)
    if lo > hi:
        return "proved"
    worst = _f(n, t, k, _argmax_f(n, t, k, lo, hi))
    if a == b == 1:
        # The uniform beta-binomial assigns mass 1/(t+1) to each count.
        passed = worst * (t + 1) * alpha.denominator <= comb(n, t) * alpha.numerator
        return "certified" if passed else "continue"
    # Beta-binomial PMF. The second representation avoids factorials on the
    # million-scale prior when only a handful of observations are available.
    if a + b > t:
        mass = Fraction(comb(a + k - 1, k) * comb(b + t - k - 1, t - k), comb(a + b + t - 1, t))
    else:
        mass = comb(t, k) * _beta(k + a, t - k + b) / _beta(a, b)
    scale = comb(n, t) * mass
    return "certified" if worst <= alpha * scale else "continue"


def hypergeom_cdf(population, bad, draws, at_most):
    """P(X <= at_most), X hypergeometric: ``draws`` without replacement, ``bad`` marked items."""
    low, high = max(0, draws - (population - bad)), min(bad, draws)
    if at_most < low:
        return Fraction(0)
    if at_most >= high:
        return Fraction(1)
    total = comb(population, draws)
    # Sum the shorter tail. Adjacent integer coefficients have an exact ratio,
    # avoiding two fresh binomial calculations for each term.
    complement = at_most - low + 1 > high - at_most
    start, stop = (at_most + 1, high) if complement else (low, at_most)
    term = comb(bad, start) * comb(population - bad, draws - start)
    count = term
    for j in range(start, stop):
        term = term * (bad - j) * (draws - j) // ((j + 1) * (population - bad - draws + j + 1))
        count += term
    return Fraction(total - count if complement else count, total)


def planned_certifies(population, tolerance, alpha, checked, defects, looks) -> str:
    """Exact hypergeometric test at pre-registered sizes, alpha / len(looks) each."""
    _check(population, tolerance, checked, defects)
    alpha = _alpha(alpha)
    if defects > tolerance:
        return "refuted"
    if checked - defects > population - tolerance - 1:
        return "proved"
    if checked not in looks:
        return "continue"
    # The p-value is largest at the smallest null count (monotone likelihood ratio).
    p = hypergeom_cdf(population, tolerance + 1, checked, defects)
    return "certified" if p <= alpha / len(looks) else "continue"


def spending_certifies(population, tolerance, alpha, checked, defects) -> str:
    """Exact hypergeometric test at EVERY check with alpha_t = alpha / (t (t + 1)) (ChatGPT R3).

    Union bound: sum over t of alpha / (t (t + 1)) = alpha, so the risk stays <= alpha under optional
    stopping; stochastic monotonicity in the defect count covers every count above the tolerance.
    """
    _check(population, tolerance, checked, defects)
    if defects > tolerance:
        return "refuted"
    if checked - defects > population - tolerance - 1:
        return "proved"
    if checked == 0:
        return "continue"
    level = _alpha(alpha) / (checked * (checked + 1))
    return (
        "certified"
        if hypergeom_cdf(population, tolerance + 1, checked, defects) <= level
        else "continue"
    )


def peeking_certifies(population, tolerance, alpha, checked, defects) -> str:
    """INVALID on purpose: the fixed-size exact test re-applied after every check. For comparison."""
    _check(population, tolerance, checked, defects)
    if defects > tolerance:
        return "refuted"
    if checked == 0:
        return "continue"
    p = hypergeom_cdf(population, tolerance + 1, checked, defects)
    return "certified" if p <= _alpha(alpha) else "continue"


def operating_characteristics(population, true_defects, rule, *, budget=None, exact=True):
    """Exact law of the audit for a given true defect count (Markov chain on (checked, defects)).

    Returns the probability of a wrong statistical certification (when the claim is false), the
    expected number of checks (escalation to the full population counts N checks) and the
    probability of escalation. ``rule(t, k)`` returns one of the four states above.
    """
    n, m = population, true_defects
    budget = n if budget is None else budget
    one = Fraction(1) if exact else 1.0
    mass = {0: one}
    out = {"certified": 0 * one, "proved": 0 * one, "refuted": 0 * one}
    expected = 0 * one
    for t in range(budget + 1):
        survivors = {}
        for k, p in mass.items():
            state = rule(t, k)
            if state != "continue":
                out[state] += p
                expected += p * t
            else:
                survivors[k] = p
        if t == budget or not survivors:
            mass = survivors
            break
        mass = {}
        for k, p in survivors.items():
            remaining = n - t
            bad = Fraction(m - k, remaining) if exact else (m - k) / remaining
            if m - k:
                mass[k + 1] = mass.get(k + 1, 0 * one) + p * bad
            if remaining - (m - k):
                mass[k] = mass.get(k, 0 * one) + p * (1 - bad)
    escalated = sum(mass.values(), 0 * one)
    expected += escalated * n
    return {
        "certified": out["certified"],
        "proved": out["proved"],
        "refuted": out["refuted"],
        "escalated": escalated,
        "expected_checks": expected,
    }


def checks_needed(population, tolerance, alpha, *, max_defects=3, prior=(1, 1)):
    """Smallest number of checks that certifies when exactly k defects are found, k = 0..max."""
    _check(population, tolerance)
    if type(max_defects) is not int or max_defects < 0:
        raise ValueError("invalid_max_defects")
    table = {}
    for k in range(min(max_defects, tolerance) + 1):
        # With k fixed, certification persists when one more good item is seen.
        # The proof and independent oracle are in research/benchmarks/r15.md.
        lo, hi = k, population - tolerance + k
        while lo < hi:
            mid = (lo + hi) // 2
            if ppr_certifies(population, tolerance, alpha, mid, k, prior) in (
                "certified",
                "proved",
            ):
                hi = mid
            else:
                lo = mid + 1
        table[k] = lo
    return table


def plan(population, tolerance, alpha, unit_cost_micros, *, assumed_defects=0, prior=(1, 1)):
    """Checks needed, their cost and the statistical risk, next to exhaustive certification."""
    _check(population, tolerance)
    if type(unit_cost_micros) is not int or unit_cost_micros < 0:
        raise ValueError("invalid_cost")
    if type(assumed_defects) is not int or not 0 <= assumed_defects <= population:
        raise ValueError("invalid_audit_input")
    table = checks_needed(population, tolerance, alpha, prior=prior)
    result = {
        "guarantee": "statistical",
        "risk_limit": str(_alpha(alpha)),
        "rule": "ppr_confidence_sequence",
        "prior": list(prior),
        "checks_if_defects_found": table,
        "cost_micros_if_no_defect": None if table[0] is None else table[0] * unit_cost_micros,
        "exhaustive": {
            "guarantee": "exact",
            "checks": population,
            "cost_micros": population * unit_cost_micros,
        },
    }
    if population <= 3000 and assumed_defects == 0:
        result.update(
            assumed_defects=0,
            expected_checks=table[0],
            expected_cost_micros=table[0] * unit_cost_micros,
            escalation_probability=0.0,
            wrong_certification_probability=0.0,
        )
    elif population <= 3000:  # quadratic exact chain; descriptive figures, not guarantees
        oc = operating_characteristics(
            population,
            assumed_defects,
            lambda t, k: ppr_certifies(population, tolerance, alpha, t, k, prior),
            exact=False,
        )
        result["assumed_defects"] = assumed_defects
        result["expected_checks"] = round(oc["expected_checks"], 3)
        result["expected_cost_micros"] = round(oc["expected_checks"] * unit_cost_micros)
        result["escalation_probability"] = round(oc["escalated"], 6)
        result["wrong_certification_probability"] = (
            round(oc["certified"], 6) if assumed_defects > tolerance else 0.0
        )
    return result


def audit_order(items, seed: bytes):
    """Committed random order: sort by SHA-256(seed || item). Uniform if the seed is uniformly
    random and unknown to the audited party until the claim is frozen (random-oracle assumption)."""
    if len(seed) < 16 or len(set(items)) != len(items):
        raise ValueError("invalid_audit_order")
    return sorted(items, key=lambda i: sha256(seed + str(i).encode("utf-8")).digest())


def audit_state(population, tolerance, alpha, outcomes, *, prior=(1, 1)):
    """State after checking items in the committed order. ``outcomes``: True = defect."""
    if any(type(x) is not bool for x in outcomes):
        raise ValueError("invalid_audit_input")
    k = sum(outcomes)
    state = ppr_certifies(population, tolerance, alpha, len(outcomes), k, prior)
    return {
        "state": state,
        "guarantee": {"certified": "statistical", "continue": None}.get(state, "exact"),
        "risk_limit": str(_alpha(alpha)) if state == "certified" else None,
        "checked": len(outcomes),
        "defects": k,
    }
